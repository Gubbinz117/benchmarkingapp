from django.core.management.base import BaseCommand, CommandError

from bronze.ingest import ingest
from bronze.models import Check


class Command(BaseCommand):
    help = "Check every Spatial Hub file now and save any that changed."

    def handle(self, *args, **options):
        checks = ingest()
        for check in checks:
            self.stdout.write(f"{check.source}: {check.get_outcome_display()} {check.detail}")
        if any(check.outcome == Check.Outcome.FAILED for check in checks):
            raise CommandError("Some files could not be ingested.")
