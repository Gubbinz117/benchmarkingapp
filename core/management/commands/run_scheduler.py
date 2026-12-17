import logging
import time

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from bronze.ingest import ingest
from bronze.schedule import due_sources
from silver.build import build_stale

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Run scheduled jobs until stopped."

    def handle(self, *args, **options):
        logger.info("Scheduler started: daily ingest at %s", settings.INGEST_TIME)
        while True:
            try:
                if due := due_sources(timezone.now(), settings.INGEST_TIME):
                    ingest(due)
                build_stale()
            except Exception:
                logger.exception("Scheduled run failed; trying again in a minute")
            time.sleep(60)
