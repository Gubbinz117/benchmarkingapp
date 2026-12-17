from django.core.management.base import BaseCommand, CommandError

from silver.build import build_stale


class Command(BaseCommand):
    help = "Rebuild silver tables whose source data or mapping changed."

    def handle(self, *args, **options):
        builds = build_stale()
        for build in builds:
            self.stdout.write(f"{build.source}: {build.error or f'{build.row_count} rows'}")
        if not all(build.ok for build in builds):
            raise CommandError("Some sources need a mapping change.")
