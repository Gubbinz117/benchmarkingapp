from django.core.management.base import BaseCommand

from silver import datasets


class Command(BaseCommand):
    help = (
        "Find the figures each source's newest saved files revised, from the version before. "
        "The scheduler does it once by itself; later revisions are found as files are rebuilt."
    )

    def handle(self, *args, **options):
        found = datasets.find_all_past_revisions()
        self.stdout.write(f"{found} revised figures recorded.")
