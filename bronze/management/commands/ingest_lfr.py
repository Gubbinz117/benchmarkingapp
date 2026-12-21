from django.core.management.base import BaseCommand, CommandError

from bronze import lfr
from bronze.models import Check


class Command(BaseCommand):
    help = "Check every Local Financial Returns file now and save any that changed."

    def handle(self, *args, **options):
        check = lfr.ingest()
        self.stdout.write(f"{check.get_outcome_display()} {check.detail}")
        for year in lfr.years():
            self.stdout.write(f"{year['year']}: {len(year['files'])} files")
        if check.outcome == Check.Outcome.FAILED:
            raise CommandError("Some files could not be saved.")
