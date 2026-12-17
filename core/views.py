import logging

from django.conf import settings
from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache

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
    return render(
        request,
        "core/home.html",
        {"version": settings.APP_VERSION, "database_ok": database_ok()},
    )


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
