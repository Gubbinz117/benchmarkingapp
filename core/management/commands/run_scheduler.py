import logging
import time

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts import demo
from accounts.outbox import notify
from accounts.views import clean_up_requests
from bronze import history, lfr, public, removal
from bronze.ingest import ingest
from bronze.schedule import due_sources
from bronze.sources import SOURCES
from bronze.storage import compact
from core import updates, upkeep
from silver import datasets, packs
from silver.build import build_stale
from silver.council_views import warm_cards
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
            asked, detail = updates.waiting(), ""
            history_only = bool(asked and asked.kind == asked.Kind.HISTORY)
            try:
                demo.remove_expired()  # visitors whose time is up (accounts/demo.py)
                removal.run_waiting()  # people's details asked to be removed (bronze/removal.py)
                removal.tell_collector()
                if asked:
                    updates.start(asked)
                due = due_sources(timezone.now(), settings.INGEST_TIME)
                if asked and not history_only:
                    due = SOURCES
                # Rule packs first, so new files are read with the newest rules.
                packs.update_all(fetch=bool(due))
                # A new install starts with the shared history. Any other only if asked.
                if history_only:
                    worked, detail = history.fetch()
                elif due and history.start("lgbf"):
                    due = SOURCES
                if due:
                    ingest(due)
                    clean_up_requests()
                build_stale()
                if (asked and not history_only) or lfr.due(timezone.now(), settings.INGEST_TIME):
                    history.start("lfr")
                    lfr.ingest()
                build_spending()
                now = timezone.now()
                again = asked and not history_only
                for source in public.SOURCES if again else public.due(now, settings.INGEST_TIME):
                    history.start(source)  # a new install: the shared earlier versions first
                    public.ingest(source)
                datasets.build_all()
                datasets.find_all_past_revisions()  # once: those in files saved before
                warm_cards()  # council pages' source cards, read ahead
                if due or tidy:
                    compact()
                    tidy = False
                failing = False
                if asked:
                    updates.finish(asked, not history_only or worked, detail)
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
