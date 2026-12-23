"""Check every rule pack in packs/: its shape, and that it reads every saved version here.

Run in CI before a pack is released (with no saved versions there, only the shape is checked),
and in the dev environment, where saved versions exist, before asking to merge a new pack.
"""

import json

from django.core.management.base import BaseCommand, CommandError

from silver import datasets, lfr, packs


class Command(BaseCommand):
    help = "Check the rule packs in packs/."

    def add_arguments(self, parser):
        parser.add_argument("--source", choices=sorted(packs.SOURCES), help="only this source")

    def handle(self, *args, **options):
        failed = False
        for source in [options["source"]] if options["source"] else packs.SOURCES:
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
                if source == "lfr" and not problem and number == max(numbers):
                    failed |= self.check_lfr(data)
                if source in packs.TABLES and not problem and number == max(numbers):
                    failed |= self.check_tables(data)
        if failed:
            raise CommandError("Some packs can't be used")

    def check_lfr(self, data) -> bool:
        """Whether the newest LFR pack misses a name, or a saved workbook doesn't add up."""
        failed = False
        for key, reading in lfr.saved(data):
            _, year, code = key.split("_", 2)
            faults = [f"unknown {kind[:-1]}: {name}" for kind, name in reading.unknown]
            faults += lfr.check(reading, data, code, year)
            for fault in faults[:10]:
                self.stderr.write(f"{key}: {fault}")
            failed |= bool(faults)
            self.stdout.write(f"{key}: {len(reading.amounts):,} figures, {len(faults)} faults")
        return failed

    def check_tables(self, data) -> bool:
        """Whether the newest pack of a source read by tables misses a column or a value."""
        failed = False
        for key, spec in data["tables"].items():
            snapshots = datasets.newest(spec)
            if snapshots is None:
                self.stdout.write(f"{data['source']}.{key}: no saved files here")
                continue
            reading = datasets.read(spec, snapshots, data["councils"], datasets.engine_of(data))
            faults = [f"unknown column: {name}" for name in reading.unknown_columns]
            faults += [
                f"unknown {dim}: {', '.join(v)}" for dim, v in reading.unknown_values.items()
            ]
            faults += reading.problems
            for fault in faults[:10]:
                self.stderr.write(f"{data['source']}.{key}: {fault}")
            failed |= bool(faults)
            self.stdout.write(
                f"{data['source']}.{key}: {len(reading.values):,} values, {len(faults)} faults"
            )
        return failed
