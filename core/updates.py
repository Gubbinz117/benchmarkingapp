"""Getting new or historic files when an administrator asks, instead of waiting for the daily check.

The page only leaves a request. The scheduler takes it, so a check asked for can never
run beside the daily one, and closing the page doesn't stop it.
"""

import logging

from django.db import DatabaseError, IntegrityError, transaction
from django.utils import timezone

from bronze.models import Check

from .models import UpdateRequest

logger = logging.getLogger(__name__)
FAILED = "It didn't finish. The app's log says why. Your data is as it was, or newer."


def ask(user, kind: str = UpdateRequest.Kind.NEW) -> None:
    """Ask for a check, unless one is already waiting or running."""
    try:
        with transaction.atomic():
            UpdateRequest.objects.create(asked_at=timezone.now(), asked_by=user, kind=kind)
    except IntegrityError:
        pass


def waiting() -> UpdateRequest | None:
    """Asked all the time by the scheduler, so a busy database only means asking again."""
    try:
        return UpdateRequest.objects.filter(finished_at=None).first()
    except DatabaseError:
        logger.exception("Couldn't look for a request to check for new files")
        return None


def start(request: UpdateRequest) -> None:
    request.started_at = timezone.now()
    request.save(update_fields=["started_at"])


def finish(request: UpdateRequest, ok: bool, detail: str = "") -> None:
    try:
        request.finished_at, request.ok = timezone.now(), ok
        request.detail = detail or (summary(request) if ok else FAILED)
        request.save(update_fields=["finished_at", "ok", "detail"])
    except DatabaseError:  # the scheduler takes it again
        logger.exception("Couldn't record that the check for new files finished")


def summary(request: UpdateRequest) -> str:
    # The run's own line for the council spending counts files that have lines of their own.
    checks = Check.objects.filter(checked_at__gte=request.started_at)
    saved = checks.filter(outcome=Check.Outcome.SAVED, snapshot__isnull=False).count()
    failed = checks.filter(outcome=Check.Outcome.FAILED).count()
    found = f"{saved} new version{'' if saved == 1 else 's'} saved" if saved else "Nothing new"
    return f"{found}. Some files couldn't be checked: see below." if failed else f"{found}."


def clear_interrupted() -> None:
    """A check that was running when the app stopped isn't tried again by itself."""
    for request in UpdateRequest.objects.filter(finished_at=None, started_at__isnull=False):
        finish(request, ok=False)
