"""Fetch the other public sources' files now, and build their tables."""

from django.core.management.base import BaseCommand, CommandError

from bronze import public


class Command(BaseCommand):
    help = "Save new versions of the other public sources' files, then build their tables."

    def add_arguments(self, parser):
        parser.add_argument("sources", nargs="*", help=f"Any of: {', '.join(public.SOURCES)}")
        parser.add_argument("--no-build", action="store_true", help="Only save the files")

    def handle(self, *args, sources, no_build, **options):
        if unknown := set(sources) - set(public.SOURCES):
            raise CommandError(f"Unknown sources: {', '.join(sorted(unknown))}")
        for source in sources or public.SOURCES:
            check = public.ingest(source)
            self.stdout.write(f"{source}: {check.outcome} {check.detail}")
        if not no_build:
            from silver import datasets

            for record in datasets.build_all():
                state = "loaded" if record.ok else "held back"
                self.stdout.write(f"{record.source}: {state}, {record.row_count:,} values "
                                  f"{record.error} {'; '.join(record.problems)}")  # fmt: skip
