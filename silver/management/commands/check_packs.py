"""Check every rule pack in packs/: its shape, and that it reads every saved version here.

Run in CI before a pack is released (with no saved versions there, only the shape is checked),
and in the dev environment, where saved versions exist, before asking to merge a new pack.
"""

import json

from django.core.management.base import BaseCommand, CommandError

from silver import packs


class Command(BaseCommand):
    help = "Check the rule packs in packs/."

    def handle(self, *args, **options):
        failed = False
        for source in packs.SOURCES:
            numbers = [number for number, _ in packs.built_in(source)]
            if numbers and sorted(numbers) != list(range(1, max(numbers) + 1)):
                self.stderr.write(f"{source}: pack numbers must run 1, 2, 3 with no gaps")
                failed = True
            for number, content in packs.built_in(source):
                try:
                    data = packs.load(content, source, number)
                    problem, changes = packs.try_pack(data)
                except (packs.PackError, json.JSONDecodeError) as error:
                    problem, changes = str(error), []
                if problem:
                    self.stderr.write(f"{source} no. {number}: {problem}")
                    failed = True
                else:
                    detail = " ".join(changes) or "no figures change"
                    self.stdout.write(f"{source} no. {number}: fine ({detail})")
        if failed:
            raise CommandError("Some packs can't be used")
