from django.core.management.base import BaseCommand, CommandError

from bronze.models import Snapshot
from silver.automap import resolve
from silver.build import build_stale
from silver.mappings import MAPPINGS
from silver.models import MappingChoice


class Command(BaseCommand):
    help = "Map the latest source columns and rebuild any silver table that's out of date."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Only show the mapping.")

    def handle(self, *args, dry_run, **options):
        failed = False
        for mapping in MAPPINGS:
            snapshot = Snapshot.objects.filter(source=mapping.source).first()
            if snapshot is None:
                self.stdout.write(f"{mapping.source}: nothing downloaded yet")
                continue
            choice = MappingChoice.objects.filter(source=mapping.source).first()
            result = resolve(mapping, snapshot, choice)
            self.stdout.write(f"{mapping.source}: {result.error or 'ok'}")
            for target, how in result.how.items():
                position = result.positions.get(target)
                name = "-" if position is None else snapshot.columns[position]
                self.stdout.write(f"  {target} <- {name} ({how})")
            for name, position in result.extras.items():
                self.stdout.write(f"  extra {name} <- {snapshot.columns[position]}")
            for position in result.new:
                self.stdout.write(f"  new, left out: {snapshot.columns[position]}")
            failed = failed or bool(result.error)
        if not dry_run:
            for build in build_stale():
                self.stdout.write(f"{build.source}: {build.error or f'{build.row_count} rows'}")
                failed = failed or not build.ok
        if failed:
            raise CommandError("Some sources need a choice on the mapping page.")
