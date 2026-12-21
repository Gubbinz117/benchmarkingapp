"""The collector: check the published files once a day until stopped (docs/COLLECTOR.md)."""

import logging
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
            time.sleep(30)

    def due(self, stamp: Path, now: datetime) -> bool:
        if not stamp.exists():
            return True
        return datetime.fromisoformat(stamp.read_text()) < last_time(now, settings.INGEST_TIME)
