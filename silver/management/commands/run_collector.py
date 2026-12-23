"""The collector: check the published files once a day until stopped (docs/COLLECTOR.md)."""

import logging
import os
import signal
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.utils import timezone

from bronze.schedule import last_time
from silver.models import RuleDraft

logger = logging.getLogger(__name__)

RETRY_AFTER = timedelta(hours=3)


class Command(BaseCommand):
    help = "Check the published files daily, and draft new rule packs, until stopped."

    def handle(self, *args, **options):
        # As a container's first process, Python would otherwise ignore being told to stop.
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        folder = Path(settings.DATA_DIR)
        propose = bool(settings.PACKS_REPO and settings.GH_TOKEN)
        logger.info("Collector started: daily check at %s", settings.INGEST_TIME)
        if not propose:
            logger.warning("Without GH_TOKEN and PACKS_REPO, changes are only written in this log")
        next_try = None
        while True:
            (folder / "alive").touch()  # read by deploy/collector-health.py
            now = timezone.now()
            if self.due(folder / "last-ok", now) and (next_try is None or now >= next_try):
                close_old_connections()
                try:
                    call_command("watch_sources", propose=propose)
                    (folder / "last-ok").write_text(now.isoformat())
                    next_try = None
                except Exception:
                    logger.exception("The check failed. Trying again in 3 hours")
                    next_try = now + RETRY_AFTER
            if propose:
                self.do_what_was_asked()
            time.sleep(10)

    def do_what_was_asked(self) -> None:
        """Make rules someone asked for in the app (docs/NAMES.md)."""
        state = RuleDraft.State
        for family in RuleDraft.objects.filter(
            state__in=(state.ASKED, state.HANDED, state.CHANGED)
        ).values_list("family", flat=True):
            logger.info("Asked in the app: %s rules (process %s)", family, os.getpid())
            try:
                call_command("watch_sources", propose=True, only=family)
            except Exception:
                logger.exception("Couldn't make the rules")
                RuleDraft.objects.filter(family=family).update(
                    state=state.FAILED,
                    problems=["The collector couldn't finish. Try again, or see its log."],
                )

    def due(self, stamp: Path, now: datetime) -> bool:
        if not stamp.exists():
            return True
        return datetime.fromisoformat(stamp.read_text()) < last_time(now, settings.INGEST_TIME)
