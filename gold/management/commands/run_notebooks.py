import logging
import time

from django.core.management.base import BaseCommand

from gold.runner import queue_stale, recover, run_next

logger = logging.getLogger(__name__)
CHECK_EVERY = 20  # seconds between looking for changed silver data


class Command(BaseCommand):
    help = "Run notebooks one at a time until stopped."

    def handle(self, *args, **options):
        recover()
        logger.info("Notebook runner started")
        checked = 0.0
        while True:
            try:
                if run_next():
                    continue
                if time.monotonic() - checked > CHECK_EVERY:
                    checked = time.monotonic()
                    if queue_stale():
                        continue
            except Exception:
                logger.exception("Notebook run failed")
                recover()
            time.sleep(1)
