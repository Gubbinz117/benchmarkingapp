import logging
import time

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.outbox import notify
from accounts.views import clean_up_requests
from bronze import history, lfr
from bronze.ingest import ingest
from bronze.schedule import due_sources
from bronze.sources import SOURCES
from bronze.storage import compact
from core import updates, upkeep
from silver import packs
from silver.build import build_stale
from silver.spending import build_spending

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Run scheduled jobs until stopped."

    def handle(self, *args, **options):
        logger.info("Scheduler started: daily ingest at %s", settings.INGEST_TIME)
        failing, tidy = False, True
        updates.clear_interrupted()
        while True:
            upkeep.look_after()  # before an update, so last night's copy predates it
            asked = updates.waiting()
            try:
                if asked:
                    updates.start(asked)
                due = SOURCES if asked else due_sources(timezone.now(), settings.INGEST_TIME)
                # Rule packs first, so new files are read with the newest rules.
                packs.update_all(fetch=bool(due))
                # Earlier versions must be saved before today's, so only on a new install.
                if due and history.start():
                    due = SOURCES
                if due:
                    ingest(due)
                    clean_up_requests()
                build_stale()
                if asked or lfr.due(timezone.now(), settings.INGEST_TIME):
                    lfr.ingest()
                build_spending()
                if due or tidy:
                    compact()
                    tidy = False
                failing = False
                if asked:
                    updates.finish(asked, ok=True)
            except Exception:
                logger.exception("Scheduled run failed; trying again in a minute")
                if asked:
                    updates.finish(asked, ok=False)
                if not failing:  # once, not every minute
                    notify("Data update failed", "The daily data update failed. See the app's log.")
                failing = True
            self.wait()

    def wait(self):
        """A minute, or until someone asks for a check."""
        for _ in range(20):
            time.sleep(3)
            if updates.waiting():
                return
