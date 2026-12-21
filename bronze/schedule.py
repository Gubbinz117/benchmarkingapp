"""Decide which sources are due a check."""

from datetime import datetime, time, timedelta

from django.utils import timezone

from .models import Check
from .sources import SOURCES

RETRY_AFTER = timedelta(hours=1)


def last_time(now: datetime, daily_at: time) -> datetime:
    """The latest moment, up to now, when the local clock showed this time."""
    local = timezone.localtime(now)
    scheduled = local.replace(
        hour=daily_at.hour, minute=daily_at.minute, second=0, microsecond=0, fold=0
    )
    return scheduled if scheduled <= local else scheduled - timedelta(days=1)


def is_due(last: Check | None, now: datetime, daily_at: time) -> bool:
    if last is None:
        return True
    if last.outcome == Check.Outcome.FAILED:
        return now - last.checked_at >= RETRY_AFTER
    return last.checked_at < last_time(now, daily_at)


def due_sources(now: datetime, daily_at: time):
    return [
        source
        for source in SOURCES
        if is_due(Check.objects.filter(source=source.key).first(), now, daily_at)
    ]
