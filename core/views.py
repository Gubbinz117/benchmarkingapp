import logging

from django.conf import settings
from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache

from bronze.models import Check, Snapshot
from bronze.sources import SOURCES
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


@never_cache
def home(request):
    context = {"version": settings.APP_VERSION, "database_ok": database_ok()}
    if context["database_ok"]:
        snapshots = Snapshot.objects.all()
        context["sources"] = [
            {
                "title": source.title,
                "check": Check.objects.filter(source=source.key).first(),
                "versions": [s for s in snapshots if s.source == source.key],
            }
            for source in SOURCES
        ]
        context["datasets"] = [
            {
                "source": mapping.source,
                "title": mapping.title,
                "last": builds.first(),
                "current": builds.filter(ok=True).first(),
            }
            for mapping in MAPPINGS
            for builds in [Build.objects.filter(source=mapping.source).select_related("snapshot")]
        ]
        context["rows_stored"] = sum(s.row_count for s in snapshots)
    return render(request, "core/home.html", context)


@never_cache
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
