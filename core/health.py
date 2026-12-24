"""The admin dashboard (user's pick): the app's health on one page, for administrators. Each part
says whether it needs a look and links to where it's dealt with."""

import logging
from datetime import timedelta

from django.conf import settings
from django.db.models import Max
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache

from accounts.access import admin_required
from accounts.models import AccountRequest, Outbox, User
from bronze.models import Check
from gold.models import Run
from reports.models import Export

from . import upkeep
from .context import held_count
from .models import Backup, UpdateRequest

logger = logging.getLogger(__name__)
STALE_BACKUP = timedelta(days=2)


def part(title, state, lines, href="", link=""):
    """One card: state is ok, warning or danger."""
    return {"title": title, "state": state, "lines": lines, "href": href, "link": link}


def sources_part():
    from silver.models import RulePack

    latest = Check.objects.values("source").annotate(last=Max("id")).values("last")
    checks = list(Check.objects.filter(id__in=latest).order_by("source"))
    failed = [c for c in checks if c.outcome == Check.Outcome.FAILED]
    held = held_count()
    waiting = RulePack.objects.filter(state=RulePack.State.WAITING).count()
    last = max((c.checked_at for c in checks), default=None)
    lines = [
        f"{len(checks)} files checked, the last at {last:%d %b %Y %H:%M}."
        if last
        else "No checks yet."
    ]
    if failed:
        names = ", ".join(c.source for c in failed[:8]) + ("…" if len(failed) > 8 else "")
        lines.append(f"{len(failed)} couldn't be checked last time: {names}.")
    if held:
        lines.append(f"{held} new versions held back by the checks, waiting for an administrator.")
    if waiting:
        lines.append(f"{waiting} new rule packs waiting for an administrator.")
    state = "danger" if held else "warning" if failed or waiting else "ok"
    return part("Sources", state, lines, reverse("data"), "Sources and data")


def names_part():
    from silver.name_views import waiting

    try:
        count = waiting()
    except Exception:  # the collector may be away: never stop the dashboard for it
        logger.exception("Health: couldn't count the names to settle")
        count = None
    if count is None:
        return part(
            "Names to settle",
            "warning",
            ["Couldn't ask the collector."],
            reverse("names"),
            "To settle",
        )
    lines = [f"{count} names the rules don't know yet." if count else "Nothing to settle."]
    return part(
        "Names to settle", "warning" if count else "ok", lines, reverse("names"), "To settle"
    )


def storage_part():
    disks = upkeep.disks()
    backup = Backup.objects.first()
    lines = [
        f"{d.name}: {d.free / upkeep.GB:.0f} GB free of {d.total / upkeep.GB:.0f} GB."
        for d in disks
    ]
    state = "danger" if any(d.low for d in disks) else "ok"
    if backup is None:
        lines.append("No backup yet." if settings.BACKUP_DAILY else "Nightly backups are off.")
        state = "warning" if settings.BACKUP_DAILY and state == "ok" else state
    else:
        where = "on the backup drive" if backup.on_drive else "on the app's own disk"
        outcome = "worked" if backup.ok else "failed"
        lines.append(f"Last backup {backup.started_at:%d %b %Y %H:%M}, {where}: {outcome}.")
        if not backup.ok or timezone.now() - backup.started_at > STALE_BACKUP:
            state = "danger"
        elif not backup.on_drive and settings.BACKUP_DIR:
            state = "warning" if state == "ok" else state
    if upkeep.drive_missing():
        lines.append("The backup drive isn't there: backups stay on the app's disk.")
        state = "danger"
    return part(
        "Storage and backups", state, lines, reverse("data") + "#checking", "Sources and data"
    )


def jobs_part():
    now = timezone.now()
    queued = Run.objects.filter(state=Run.State.QUEUED).count()
    running = Run.objects.filter(state=Run.State.RUNNING).count()
    exports = Export.objects.filter(state__in=[Export.State.QUEUED, Export.State.RUNNING]).count()
    failed_runs = Run.objects.filter(state=Run.State.FAILED, **since(now, "queued_at")).count()
    failed_exports = Export.objects.filter(state=Export.State.FAILED, **since(now)).count()
    update = UpdateRequest.objects.filter(finished_at=None).first()
    lines = [f"Flows: {running} running, {queued} waiting. PDFs: {exports} being made."]
    if failed_runs or failed_exports:
        lines.append(f"In the last day {failed_runs} flows and {failed_exports} PDFs failed.")
    if update:
        lines.append(f"A check for new files was asked for at {update.asked_at:%H:%M}.")
    return part("Jobs", "warning" if failed_runs or failed_exports else "ok", lines)


def since(now, field="created_at"):
    return {f"{field}__gte": now - timedelta(days=1)}


def people_part():
    asked = AccountRequest.objects.exclude(confirmed_at=None).count()
    stuck = Outbox.objects.exclude(error="").count()
    queued = Outbox.objects.count()
    visitors = User.objects.exclude(demo_until=None).count()
    people = User.objects.filter(demo_until=None, is_active=True).count()
    lines = [
        f"{people} {'person' if people == 1 else 'people'} can sign in; "
        f"{visitors} demo {'visitor' if visitors == 1 else 'visitors'} now."
    ]
    if asked:
        lines.append(f"{asked} account requests waiting.")
    lines.append(
        f"{queued} emails and notices waiting to go{f', {stuck} failing' if stuck else ''}."
    )
    state = "warning" if asked or stuck else "ok"
    return part("People and messages", state, lines, reverse("people"), "People")


@never_cache
@admin_required
def health(request):
    parts = [sources_part(), names_part(), storage_part(), jobs_part(), people_part()]
    return render(request, "core/health.html", {"parts": parts, "version": settings.APP_VERSION})
