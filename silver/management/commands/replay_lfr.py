"""Replay the council spending workbooks as if each had just been published.

Each year is read knowing only the names seen in earlier years, then compared with what the
whole rule pack reads. It shows how the app would have coped, and that nothing it doesn't know
is put in the wrong place. Run it where the workbooks are saved, after changing how they're
read (about a minute): it only reads.
"""

import copy
import gzip
import io
import json
import warnings
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

import openpyxl
from django.core.management.base import BaseCommand, CommandError

from silver import lfr
from silver.lfr_sheet import plain

KINDS = ("services", "lines")


class Listening(lfr.Rules):
    """Rules that note which of their names were used."""

    def __init__(self, pack, code):
        super().__init__(pack, code)
        self.used = set()

    def find(self, kind, headings):
        names = [name for name in map(lfr.plain, headings) if name]
        for start in range(len(names)):
            name = " > ".join(names[start:])
            if name in self.by_name[kind]:
                self.used.add((kind, name))
                break
        return super().find(kind, headings)


def sheets(content: bytes) -> list[tuple[str, list]]:
    warnings.filterwarnings("ignore")  # openpyxl's, about headers and footers
    book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    return [(sheet.title, [list(row) for row in sheet.values]) for sheet in book.worksheets]


def forget(pack: dict, code: str, seen: set[tuple[str, str]]) -> dict:
    """The pack without the names that hadn't been seen yet."""
    pack = copy.deepcopy(pack)
    spec = pack["returns"][code]
    for kind in KINDS:
        for items in [spec[kind], *([pack["lines"]] if kind == "lines" else [])]:
            for key, item in list(items.items()):
                item["names"] = [name for name in item["names"] if (kind, name) in seen]
                if not item["names"]:
                    del items[key]
        spec["ignore"][kind] = [name for name in spec["ignore"][kind] if (kind, name) in seen]
    return pack


def compare(whole: dict, found: dict) -> tuple[int, list]:
    """How many figures were left out, and any that aren't what the whole pack reads."""
    wrong = [
        key for key, item in found.items() if key not in whole or whole[key].value != item.value
    ]
    return len(whole.keys() - found.keys()), wrong


class Command(BaseCommand):
    help = "Replay past council spending workbooks as if newly published."

    def handle(self, *args, **options):
        from bronze.models import Snapshot
        from silver import packs, spending

        built_in = packs.built_in("lfr")
        pack = max((json.loads(text) for _, text in built_in), key=lambda p: p["number"])
        newest = {}
        for snapshot in Snapshot.objects.filter(source__startswith="lfr_", encoding="xlsx"):
            _, year, code = snapshot.source.split("_", 2)
            if code in pack["returns"]:
                newest.setdefault((year, code), snapshot)
        if not newest:
            raise CommandError("No council spending workbooks are saved here")
        contents = [gzip.decompress(item.original.content) for item in newest.values()]
        with ProcessPoolExecutor(2) as pool:
            books = dict(zip(newest, pool.map(sheets, contents), strict=True))
        council = lfr.council_names(pack)

        def read(year, code, rules) -> lfr.Reading:
            reading = lfr.Reading()
            bodies = lfr.body_names(pack["returns"][code])
            for title, rows in books[year, code]:
                title = " ".join(title.split())
                if name := (bodies.get(plain(title), "") if bodies else council(title)):
                    lfr.read_sheet(rows, name, rules, year, reading)
            reading.drop_doubtful_sums()
            return reading

        whole, used = {}, {}
        for year, code in books:
            rules = Listening(pack, code)
            whole[year, code], used[year, code] = read(year, code, rules), rules.used
        shared = {("lines", name) for item in pack["lines"].values() for name in item["names"]}
        mistakes, counts = 0, defaultdict(int)
        for year, code in sorted(books):
            earlier = [key for key in books if key[0] < year]
            past = [key for key in earlier if key[1] == code]
            if not past:
                continue
            seen = set().union(*(used[key] for key in past))
            # A main line's name is known from any return.
            seen |= shared & set().union(*(used[key] for key in earlier))
            known = forget(pack, code, seen)
            reading = read(year, code, lfr.Rules(known, code))
            missing, wrong = compare(whole[year, code].amounts, reading.amounts)
            before = {key[1:] for key in whole[max(past)].amounts}
            held = (
                reading.problems
                or lfr.check(reading, known, code, year)
                or spending.gaps(reading, pack, code, before)
            )
            outcome = "held back" if held else "loads with gaps" if reading.unknown else "loads"
            counts[outcome] += 1
            mistakes += len(wrong)
            self.stdout.write(
                f"{year} {code}: {outcome}, {len(reading.unknown)} unknown names, "
                f"{missing} of {len(whole[year, code].amounts)} figures left out, "
                f"{len(wrong)} wrong"
            )
        self.stdout.write(", ".join(f"{count} {name}" for name, count in counts.items()))
        if mistakes:
            raise CommandError(f"{mistakes} figures would have been wrong")
        self.stdout.write("No figure would have been wrong")
