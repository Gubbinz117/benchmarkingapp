import logging
import time

from django.core.management.base import BaseCommand

from accounts import outbox
from gold import runner
from reports import export

logger = logging.getLogger(__name__)
CHECK_EVERY = 20  # seconds between looking for changed silver data


class Command(BaseCommand):
    help = "Send emails and notices, make PDFs and run flows, one at a time, until stopped."

    def handle(self, *args, **options):
        runner.recover()
        export.recover()
        logger.info("Waiting for notebooks and reports")
        checked = 0.0
        while True:
            try:
                outbox.send_waiting()
                # PDFs first: someone is waiting for them, and they're quicker.
                if export.run_next() or runner.run_next():
                    continue
                if time.monotonic() - checked > CHECK_EVERY:
                    checked = time.monotonic()
                    if runner.queue_stale():
                        continue
            except Exception:
                logger.exception("Background job failed")
                runner.recover()
                export.recover()
            time.sleep(1)
