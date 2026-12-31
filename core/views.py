import logging
from collections import Counter
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.db import DatabaseError, connection
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import cache_control, never_cache
from django.views.decorators.http import require_GET, require_POST

from accounts.access import admin_required
from bronze import lfr
from bronze.models import Check, Snapshot
from bronze.sources import SOURCES
from reports.pictures import picture_svg
from silver import cost_checks, layer, name_views, prices, spending
from silver.council_views import topic_list
from silver.models import Build, CostCheck

from . import updates, upkeep
from .models import Backup, UpdateRequest

logger = logging.getLogger(__name__)

GROUPS = {
    "top": "In the top quarter",
    "bottom": "In the bottom quarter",
    "better": "Better than last time",
    "worse": "Worse than last time",
}


def database_ok() -> bool:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM django_migrations")
            cursor.fetchone()
    except DatabaseError:
        logger.exception("Database check failed")
        return False
    return True


def data_files() -> list[dict]:
    """Every source file: its last check, saved versions and clean data."""
    snapshots = list(Snapshot.objects.all())
    files = []
    for source in SOURCES:
        builds = Build.objects.filter(source=source.key).select_related("snapshot")
        last = builds.first()
        if last is None:
            state, label = "idle", "Not built yet"
        elif last.held:
            state, label = "danger", "New version held back"
        elif not last.ok:
            state, label = "danger", "Needs your choice"
        elif last.to_review:
            state, label = "warning", "Check changes"
        else:
            state, label = "success", "Up to date"
        files.append(
            {
                "source": source.key,
                "title": source.title,
                "check": Check.objects.filter(source=source.key).first(),
                "versions": [s for s in snapshots if s.source == source.key],
                "last": last,
                "current": builds.filter(ok=True).first(),
                "state": state,
                "label": label,
            }
        )
    return files


def council_results(user, council: str = "") -> list[dict]:
    """A council's latest figure for every indicator (theirs by default), with its groups."""
    council = council or user.council
    indicators = {item.code: item for item in layer.indicators(user)}
    found = {
        row.code: row
        for row in layer.values(user)
        .filter(local_authority=council, price_basis="real", is_latest=True)
        .exclude(value=None)
        if row.code in indicators
    }
    results = []
    for code, indicator in indicators.items():
        if not (row := found.get(code)):
            continue
        groups = []
        if row.scot_rank:
            # Not every council has a result, so a quarter depends on how many were ranked.
            if row.scot_rank <= row.scot_count / 4:
                groups.append("top")
            elif row.scot_rank > row.scot_count * 3 / 4:
                groups.append("bottom")
        if gain := row.previous_aim_change:
            groups.append("better" if gain > 0 else "worse")
        query = urlencode({"council": council, "basis": "real", "period": row.year})
        drill = reverse("indicator-drill", args=[code]) + "?" + query
        results.append({"indicator": indicator, "row": row, "groups": groups, "drill": drill})
    return results


@never_cache
def home(request):
    if not database_ok():
        return render(request, "core/home.html", {"database_ok": False})
    files = data_files()
    results = council_results(request.user) if request.user.council else []
    counts = Counter(group for result in results for group in result["groups"])
    lfr_check = Check.objects.filter(source=lfr.SOURCE).first()
    names = layer.values(request.user).order_by("local_authority")
    return render(
        request,
        "core/home.html",
        {
            "database_ok": True,
            "last_check": Check.objects.first(),
            "check_time": settings.INGEST_TIME,
            "spending_held": sum(not item.ok for item in spending.last_builds().values()),
            "lfr_failed": getattr(lfr_check, "outcome", "") == Check.Outcome.FAILED,
            "failed_files": [
                f for f in files if f["check"] and f["check"].outcome == Check.Outcome.FAILED
            ],
            "unranked": [item for item in layer.indicators(request.user) if item.problem],
            "attention": [f for f in files if f["state"] in ("danger", "warning")],
            "councils": names.values_list("local_authority", flat=True).distinct(),
            "results": results,
            "groups": [(key, label, counts[key]) for key, label in GROUPS.items()],
            "areas": sorted({r["indicator"].service_area for r in results} - {""}),
            # Every topic, from every source, as on the council page.
            "topics": topic_list(request.user)[1:],
        },
    )


@require_POST
def choose_council(request):
    name = request.POST.get("council", "")
    if layer.values(request.user).filter(local_authority=name).exists():
        request.user.council = name
        request.user.save(update_fields=["council"])
    back = request.POST.get("back", "")
    if back.startswith("/councils/") and "//" not in back:  # chosen on a council page
        return redirect(back)
    return redirect("home")


@require_GET
@cache_control(private=True, max_age=86400)
def council_map(request):
    """Scotland with one council picked out, for the overview."""
    svg = picture_svg("councils", "#8b5aa8", request.GET.get("council", ""), "#ffffff")
    return HttpResponse(svg, content_type="image/svg+xml")


def other_sources() -> list[dict]:
    """The other public sources, read whole: their files, tables and checks, for the Data page."""
    from django.db.models import Count

    from bronze import public
    from silver.models import SourceCheck, SourceRevision, SourceTable

    found = []
    for source, title in public.SOURCES.items():
        files = [
            {"title": item.title + (f", {key.rsplit('_', 1)[1]}" if key != item.key else ""),
             "versions": list(Snapshot.objects.filter(source=key)[:3])}
            for item in public.files_of(source)
            for key in public.saved_keys(item)
        ]  # fmt: skip
        tables = list(SourceTable.objects.filter(source=source))
        builds = {}
        for build in Build.objects.filter(source__startswith=f"{source}."):  # newest first
            builds.setdefault(build.source, build)
        names = {f"{source}.{t.key.partition('.')[2]}" for t in tables} | set(builds)
        revised = dict(
            SourceRevision.objects.filter(table__source=source)
            .values("table__key")
            .annotate(n=Count("id"))
            .values_list("table__key", "n")
        )
        check = SourceCheck.objects.filter(source=source).first()
        found.append({
            "source": source, "title": title, "files": files,
            "check": Check.objects.filter(source=source).first(),
            "tables": [{"name": name, "table": next((t for t in tables if t.key == name), None),
                        "build": builds.get(name), "revised": revised.get(name, 0)}
                       for name in sorted(names)],
            "rebuilt": check,
            "compared": sum(sum(v.values()) for v in check.compared.values()) if check else 0,
        })  # fmt: skip
    return found


@never_cache
def data(request):
    from silver import packs
    from silver.models import RulePack

    rules = []
    for source in packs.SOURCES:
        packs.active_pack(source)
        stored = list(RulePack.objects.filter(source=source))
        rules.append(
            {
                "source": source,
                "active": next((p for p in stored if p.state == RulePack.State.ACTIVE), None),
                "waiting": [p for p in stored if p.state == RulePack.State.WAITING],
                "old": [p for p in stored if p.state == RulePack.State.OLD],
                "refused": [p for p in stored if p.state == RulePack.State.REFUSED][:3],
            }
        )
    lfr_years, cost_check = lfr.years(), CostCheck.objects.first()
    builds = spending.last_builds()
    for year in lfr_years:
        for file in year["files"]:
            file["build"] = builds.get(f"lfr_{year['year']}_{file['code']}")
        loaded = [file["build"] for file in year["files"] if file["build"]]
        year["rows"] = sum(item.row_count for item in loaded if item.ok)
        year["to_check"] = sum(not item.ok or item.to_review for item in loaded)
    context = {
        "sources": other_sources(),
        "files": data_files(),
        "rules": rules,
        "lfr_check": Check.objects.filter(source=lfr.SOURCE).first(),
        "lfr_years": lfr_years,
        "price_base": prices.base_year(),
        "cost_check": cost_check,
        "cost_differences": cost_checks.groups(cost_check) if cost_check else [],
        "unpriced": sorted({y["year"] for y in lfr_years if y["rows"]} - prices.factors().keys()),
    }
    if request.user.is_staff:
        context |= {
            "disks": upkeep.disks(),
            "new_names": name_views.waiting(),
            "backup": Backup.objects.first(),
            "good_backup": Backup.objects.filter(ok=True).first(),
            "backups_on": settings.BACKUP_DAILY,
            "drive_missing": upkeep.drive_missing(),
            "has_history": bool(settings.HISTORY_REPO),
            "update": UpdateRequest.objects.first(),
        }
    return render(request, "core/data.html", context)


@admin_required
@require_POST
def check_now(request):
    kind = UpdateRequest.Kind.NEW
    if request.POST.get("kind") == UpdateRequest.Kind.HISTORY and settings.HISTORY_REPO:
        kind = UpdateRequest.Kind.HISTORY
    updates.ask(request.user, kind)
    return redirect("data")


@never_cache
@admin_required
@require_GET
def check_status(request):
    last = UpdateRequest.objects.first()
    return JsonResponse({"active": bool(last and last.finished_at is None)})


@never_cache
@login_not_required
def healthz(request):
    ok = database_ok()
    return JsonResponse(
        {
            "status": "ok" if ok else "error",
            "version": settings.APP_VERSION,
            "database": "ok" if ok else "error",
        },
        status=200 if ok else 503,
    )


@never_cache
def appearance(request):
    """Each person's look for the site: a style, colours and fonts (core/themes.py).

    The look's classes go on <html> (so the page's scroll bar follows them too).
    Choices apply as they're made: the page sends the form and swaps in the new look without
    reloading (`appearance.js`); without scripts, saving reloads the page."""
    from . import themes

    user = request.user
    if request.method == "POST":
        if "reset" in request.POST:
            user.theme = {}
        else:
            raw = {key: request.POST.get(key, "") for key in themes.DEFAULT}
            if raw["accent"] == "own":
                raw["accent"] = request.POST.get("own_accent", "")
            # Only what differs from the standard look is kept.
            user.theme = {
                key: value
                for key, value in themes.clean(raw).items()
                if value != themes.DEFAULT[key]
            }
        user.save(update_fields=["theme"])
        if request.headers.get("Accept") == "application/json":
            style = themes.STYLES[themes.clean(user.theme)["style"]]
            heading = style["heading"]
            return JsonResponse({
                "css": themes.css(user.theme),
                "class": themes.body_class(user.theme),
                "font": themes.FONTS[style["font"]][0],
                "heading": "the text's font" if heading == "same" else themes.FONTS[heading][0],
            })  # fmt: skip
        return redirect("appearance")
    theme = themes.clean(user.theme)
    style_default = themes.STYLES[theme["style"]]
    context = {
        "theme": theme,
        "styles": themes.STYLES,
        "accents": themes.ACCENTS,
        "own_accent": theme["accent"] not in themes.ACCENTS,
        "modes": themes.MODES,
        "backgrounds": themes.BACKGROUNDS,
        "sidebars": themes.SIDEBARS,
        "fonts": [(key, label, stack) for key, (label, stack) in themes.FONTS.items()],
        "font_now": themes.FONTS[themes.chosen(theme)["font"]][1],
        "heading_now": themes.FONTS[themes.chosen(theme)["heading"]][1],
        "style_font": themes.FONTS[style_default["font"]][0],
        "style_heading": "the text's font"
        if style_default["heading"] == "same"
        else themes.FONTS[style_default["heading"]][0],
        "sizes": {key: label for key, (label, _) in themes.SIZES.items()},
        "corners": themes.CORNERS,
        "standard": not user.theme,
    }
    return render(request, "core/appearance.html", context)
