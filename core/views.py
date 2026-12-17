import logging

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache

from bronze.models import Check, Snapshot
from bronze.sources import SOURCES
from silver import layer
from silver.mappings import MAPPINGS
from silver.models import Build

logger = logging.getLogger(__name__)


def database_ok() -> bool:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM django_migrations")
            cursor.fetchone()
    except DatabaseError:
        logger.exception("Database check failed")
        return False
    return True


def raw_files() -> list[dict]:
    snapshots = list(Snapshot.objects.all())
    return [
        {
            "title": source.title,
            "check": Check.objects.filter(source=source.key).first(),
            "versions": [s for s in snapshots if s.source == source.key],
        }
        for source in SOURCES
    ]


def clean_datasets() -> list[dict]:
    datasets = []
    for mapping in MAPPINGS:
        builds = Build.objects.filter(source=mapping.source).select_related("snapshot")
        last = builds.first()
        if last is None:
            state, label = "idle", "Not built yet"
        elif not last.ok:
            state, label = "danger", "Needs your choice"
        elif last.to_review:
            state, label = "warning", "Check changes"
        else:
            state, label = "success", "Up to date"
        datasets.append(
            {
                "source": mapping.source,
                "title": mapping.title,
                "last": last,
                "current": builds.filter(ok=True).first(),
                "state": state,
                "label": label,
            }
        )
    return datasets


@never_cache
def home(request):
    if not database_ok():
        return render(request, "core/home.html", {"database_ok": False})
    files, datasets = raw_files(), clean_datasets()
    return render(
        request,
        "core/home.html",
        {
            "database_ok": True,
            "last_check": Check.objects.first(),
            "check_time": settings.INGEST_TIME,
            "versions": sum(len(file["versions"]) for file in files),
            "rows_stored": sum(v.row_count for file in files for v in file["versions"]),
            "failed_files": [
                f for f in files if f["check"] and f["check"].outcome == Check.Outcome.FAILED
            ],
            "unranked": [item for item in layer.indicators(request.user) if item.problem],
            "attention": [d for d in datasets if d["state"] in ("danger", "warning")],
        },
    )


@never_cache
def raw(request):
    return render(request, "core/raw.html", {"files": raw_files()})


@never_cache
def clean(request):
    return render(request, "core/clean.html", {"datasets": clean_datasets()})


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
