"""Removing someone's details from the Care Inspectorate's files (docs/datasets/03).

Its Datastore names each service's manager and gives its address, phone and email, so for a
childminder, a person working at home. An administrator can remove those details for a service,
by its registration number: from every saved version and, through the removal list, from each
new file before it's saved, so next month's file doesn't bring them back. Grades, type, places
and council stay, so no figure changes. The service's name and provider go too if chosen: for a
childminder they're the person's own name.

This is the one exception to bronze being append-only. The database lets an original change only
while this module holds a permit for it (`Blanking`), and only for these files (migration 0006).
The checksum saved with each version stays the file's as downloaded, so a blanked copy is never
taken for a new version. The list holds numbers only, never the details removed.
"""

import csv
import gzip
import io
import logging
import re

from django.db import transaction
from django.utils import timezone

from .models import Blanking, OriginalFile, RemovedService, Row, Snapshot
from .parse import normalise

logger = logging.getLogger(__name__)

PREFIX = "ci_"  # the sources whose files hold personal details
NUMBER = re.compile(r"CS\d{6,12}")
NUMBER_COLUMNS = ("csnumber", "casenumber")  # March 2016's file says CaseNumber
# Every spelling these columns have had since 2015, normalised.
DETAILS = {
    "managername", "servicephonenumber", "eformsemailaddress", "serviceemail", "addressline1",
    "addressline2", "addressline3", "addressline4", "servicetown", "servicepostcode", "chopuprn",
}  # fmt: skip
NAMES = {"servicename", "serviceprovider"}


class RemovalError(Exception):
    """Its text is shown to the administrator."""


def holds_details(source: str) -> bool:
    return source.startswith(PREFIX)


def clean_number(text: str) -> str:
    number = re.sub(r"\s", "", text).upper()
    if not NUMBER.fullmatch(number):
        raise RemovalError("A registration number is CS and then digits, such as CS2003001025.")
    return number


def removal_list() -> dict[str, bool]:
    """{registration number: whether the name goes too}."""
    return dict(RemovedService.objects.values_list("number", "name_too"))


def decode(content: bytes) -> tuple[str, str]:
    """As parse.sheets reads it: UTF-8 (with or without a mark), else Windows."""
    try:
        return "utf-8-sig" if content.startswith(b"\xef\xbb\xbf") else "utf-8", content.decode(
            "utf-8-sig"
        )
    except UnicodeDecodeError:
        return "cp1252", content.decode("cp1252")


def number_column(header: list[str]) -> int | None:
    return next((header.index(name) for name in NUMBER_COLUMNS if name in header), None)


def blank(content: bytes, removals: dict[str, bool]) -> tuple[bytes, int]:
    """The file with the listed services' details blanked, and how many lines changed. Every
    other value stays as it was; the quoting of the whole file may change."""
    if not removals:
        return content, 0
    encoding, text = decode(content)
    lines = list(csv.reader(io.StringIO(text, newline="")))
    if not lines:
        return content, 0
    header = [normalise(cell) for cell in lines[0]]
    at = number_column(header)
    if at is None:
        raise RemovalError("The file has no registration numbers, so nothing can be removed.")
    details = [i for i, name in enumerate(header) if name in DETAILS]
    names = [i for i, name in enumerate(header) if name in NAMES]
    changed = 0
    for line in lines[1:]:
        number = line[at].strip().upper() if at < len(line) else ""
        if number not in removals:
            continue
        gone = details + (names if removals[number] else [])
        if any(line[i] for i in gone if i < len(line)):
            for i in gone:
                if i < len(line):
                    line[i] = ""
            changed += 1
    if not changed:
        return content, 0
    out = io.StringIO(newline="")
    ending = "\r\n" if b"\r\n" in content[:100_000] else "\n"
    csv.writer(out, lineterminator=ending).writerows(lines)
    return out.getvalue().encode(encoding), changed


def blank_saved(removals: dict[str, bool]) -> int:
    """Blank them in every saved version. Returns how many versions changed."""
    changed = 0
    for snapshot in Snapshot.objects.filter(source__startswith=PREFIX).iterator():
        if Row.objects.filter(snapshot=snapshot).exists():
            raise RemovalError(f"{snapshot.source} has rows kept apart from its file.")
        content = gzip.decompress(OriginalFile.objects.get(snapshot=snapshot).content)
        new, lines = blank(content, removals)
        if not lines:
            continue
        with transaction.atomic():
            permit = Blanking.objects.create(snapshot=snapshot)
            OriginalFile.objects.filter(snapshot=snapshot).update(
                content=gzip.compress(new, mtime=0)
            )
            permit.delete()
        changed += 1
    return changed


def ask(number: str, name_too: bool, by=None) -> RemovedService:
    """Put a service on the removal list. New files leave its details out from now on, and the
    scheduler blanks the saved ones (`run_waiting`), so it never runs beside a check for files."""
    number = clean_number(number)
    entry, made = RemovedService.objects.get_or_create(
        number=number,
        defaults={"name_too": name_too, "removed_at": timezone.now(), "removed_by": by},
    )
    if not made and name_too and not entry.name_too:
        entry.name_too, entry.done_at, entry.sent = True, None, False
        entry.save()
    return entry


def run_waiting() -> int:
    """Blank the details of services put on the list since the last run. Returns how many."""
    waiting = list(RemovedService.objects.filter(done_at=None))
    if not waiting:
        return 0
    changed = blank_saved({entry.number: entry.name_too for entry in waiting})
    rebuild()
    RemovedService.objects.filter(pk__in=[e.pk for e in waiting]).update(done_at=timezone.now())
    logger.info("Removed the details of %s services from %s saved versions", len(waiting), changed)
    return len(waiting)


def remove(number: str, name_too: bool, by=None) -> RemovedService:
    """Put it on the list and blank it now (the collector, and tests)."""
    entry = ask(number, name_too, by)
    run_waiting()
    return entry


def rebuild() -> None:
    """The clean tables made from these files, read again from the blanked originals."""
    from silver import datasets, packs

    source = PREFIX.rstrip("_")
    if source in packs.TABLES and (active := packs.active_pack(source)):
        for key in active.content["tables"]:
            datasets.build_all(f"{source}.{key}")


def find(text: str, limit: int = 20) -> list[dict]:
    """Services in the newest file whose number or name holds `text`, with what's held."""
    latest = Snapshot.objects.filter(source__startswith=PREFIX).first()
    text = text.strip().lower()
    if latest is None or len(text) < 3:
        return []
    content = gzip.decompress(latest.original.content)
    lines = csv.reader(io.StringIO(decode(content)[1], newline=""))
    columns = next(lines)
    header = [normalise(cell) for cell in columns]
    at, shown = number_column(header), DETAILS | NAMES
    if at is None:
        return []
    found = []
    for line in lines:
        cells = dict(zip(header, line, strict=False))
        named = " ".join(cells.get(name, "") for name in NAMES).lower()
        if text in line[at].lower() or text in named:
            held = [(columns[i], line[i]) for i, name in enumerate(header)
                    if name in shown and i < len(line) and line[i]]  # fmt: skip
            found.append({"number": line[at].strip().upper(), "name": cells.get("servicename", ""),
                          "held": held})  # fmt: skip
            if len(found) >= limit:
                break
    return found


def tell_collector() -> int:
    """Send the services not yet sent to the owner's collector, which blanks its own copies.
    Tried again later if it doesn't answer (at most every 10 minutes). Returns how many."""
    from django.core.cache import cache

    from silver import collector_api

    waiting = list(RemovedService.objects.filter(sent=False).exclude(done_at=None))
    if not waiting or not collector_api.linked() or not cache.add("removal-told", 1, 600):
        return 0
    try:
        collector_api.call(
            {"remove": [{"number": e.number, "name_too": e.name_too} for e in waiting]}
        )
    except collector_api.CollectorError as error:
        logger.warning(
            "The collector wasn't told of %s removals; trying again later: %s", len(waiting), error
        )
        return 0
    RemovedService.objects.filter(pk__in=[e.pk for e in waiting]).update(sent=True)
    return len(waiting)


def take(entries) -> int:
    """The collector's side: the app's list, blanked here too. Returns how many were new."""
    if not isinstance(entries, list) or len(entries) > 1000:
        raise RemovalError("That list can't be read.")
    new = 0
    for item in entries:
        if not isinstance(item, dict):
            raise RemovalError("That list can't be read.")
        number, name_too = clean_number(str(item.get("number", ""))), item.get("name_too") is True
        known = RemovedService.objects.filter(number=number).first()
        new += known is None or (name_too and not known.name_too)
        ask(number, name_too)
    run_waiting()
    return new
