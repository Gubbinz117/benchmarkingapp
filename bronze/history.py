"""Shared history (docs/COLLECTOR.md): earlier versions of the published files, for any install.

Each family of files has one GitHub release, tagged `history-<family>`: every original gzipped,
and a numbered `index-<n>.json` that lists them, of which the highest counts. The collector
adds to it (`silver/share.py`). A new install loads it before its first download, and an
administrator can fetch it at any time from the Data page: versions this install lacks take
their place by date, and the figures' amendments are worked out again. It needs no token.

The checksums prove a file arrived whole, not who made it, so only the repo's owner is trusted.
Everything here is data: a file is read by the same rules as a download, and never run.
"""

import gzip
import hashlib
import io
import json
import logging
import re
import tempfile
import time
import urllib.error
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import lfr, public
from .ingest import MAX_BYTES, save_version
from .models import Check, Snapshot
from .parse import NotTheFile
from .sources import HOST, SOURCES

logger = logging.getLogger(__name__)

FORMAT = 1
LGBF = {source.key: source for source in SOURCES}
WORKBOOKS = ("xlsx", "xlsm", "xls", "ods", "csv")
INDEX = re.compile(r"^index-(\d+)\.json$")
FILE = re.compile(r"^[a-z0-9_-]+-\d{8}T\d{6}-[0-9a-f]{8}\.(?:csv|xlsx|xlsm|xls|ods|zip)\.gz$")
SHA = re.compile(r"^[0-9a-f]{64}$")
MAX_URL = 2000  # gov.scot's file addresses reach 561 characters
MAX_TOTAL = 2 * 1024 * 1024 * 1024
MAX_INDEX = 20 * 1024 * 1024
MAX_PAGES = 10
ATTEMPTS = 3


class HistoryError(Exception):
    """The shared history can't be used."""


@dataclass(frozen=True)
class Family:
    """Files that are published, saved and shared together."""

    key: str
    title: str
    hosts: frozenset  # where its files may come from
    keys: re.Pattern  # the sources that belong to it
    formats: tuple = WORKBOOKS

    def saved(self):
        """What this install has of it, newest first. Documents aren't shared, only figures."""
        if self.key in ("lgbf", "lfr"):
            found = Snapshot.objects.filter(source__startswith=f"{self.key}_")
        else:
            found = Snapshot.objects.filter(source__regex=self.keys.pattern)
        return found.filter(encoding__in=self.formats) if self.key != "lgbf" else found

    def format_of(self, snapshot: Snapshot) -> str:
        return LGBF[snapshot.source].format if self.key == "lgbf" else snapshot.encoding

    def allows(self, source: str, file_format: str) -> bool:
        if self.key == "lgbf":
            return source in LGBF and LGBF[source].format == file_format
        return bool(self.keys.match(source)) and file_format in self.formats


def public_family(source: str) -> Family:
    """One of the other sources (bronze/public.py): its files, each year's too (`ccr_fife_2024`),
    from the hosts its finders use. Spreadsheets, CSV and zip files only."""
    files = public.files_of(source)
    keys = "|".join(sorted(re.escape(item.key) for item in files))
    return Family(
        source, public.SOURCES[source], frozenset(item.find.host for item in files),
        re.compile(rf"^(?:{keys})(?:_(?:19|20)\d\d(?:\d\d)?)?$"), (*WORKBOOKS, "zip"),
    )  # fmt: skip


FAMILIES = {
    "lgbf": Family("lgbf", "LGBF", frozenset({HOST}), re.compile(r"^lgbf_[a-z_]+$")),
    "lfr": Family(
        "lfr",
        "council spending",
        frozenset({lfr.HOST}),
        re.compile(r"^lfr_20\d\d-\d\d_[a-z0-9-]{1,40}$"),
    ),  # fmt: skip
    **{source: public_family(source) for source in public.SOURCES},
}


def file_name(item: dict) -> str:
    when = datetime.fromisoformat(item["ingested_at"])
    return f"{item['source']}-{when:%Y%m%dT%H%M%S}-{item['sha256'][:8]}.{item['format']}.gz"


def read_index(content: bytes, family: str) -> list[dict]:
    """The versions an index lists, oldest first. Raise HistoryError if anything is odd."""
    try:
        index = json.loads(content)
        if index["format"] != FORMAT or index["source"] != family:
            raise HistoryError("The history's index is for another version of the app")
        versions = index["versions"]
        for version in versions:
            when = datetime.fromisoformat(version["ingested_at"])
            address = urlsplit(version["url"])
            fine = (
                timezone.is_aware(when)
                and when <= timezone.now()
                and address.scheme == "https"
                and address.hostname in FAMILIES[family].hosts
                and len(version["url"]) <= MAX_URL
                and SHA.match(version["sha256"])
                and FAMILIES[family].allows(version["source"], version["format"])
                and FILE.match(version["file"])
                and version["file"] == file_name(version)
                and isinstance(version["size"], int)
                and 0 < version["size"] <= MAX_BYTES
                and isinstance(version["source_modified"], str)
                and len(version["source_modified"]) <= 50
                and version["source_modified"].isprintable()
            )
            if not fine:
                raise HistoryError("The history's index has an entry that isn't allowed")
        return sorted(versions, key=lambda item: datetime.fromisoformat(item["ingested_at"]))
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise HistoryError(
            f"The history's index can't be read: {type(error).__name__}: {str(error)[:200]}"
        ) from None


def get(url: str, limit: int = 0) -> bytes:
    from silver import packs

    for attempt in range(1, ATTEMPTS + 1):
        try:
            return packs.github(url, limit or packs.MAX_BYTES)
        except OSError as error:
            code = error.code if isinstance(error, urllib.error.HTTPError) else 500
            if code < 500 or attempt == ATTEMPTS:
                raise
            time.sleep(2**attempt)
    raise AssertionError("unreachable")


def published(family: str) -> dict[str, str]:
    """Each file in the family's release and its address, or nothing if there's no release."""
    from silver.packs import API_HOST

    repo = f"https://{API_HOST}/repos/{settings.HISTORY_REPO}/releases"
    try:
        release = json.loads(get(f"{repo}/tags/history-{family}"))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return {}
        raise
    found = {}
    for page in range(1, MAX_PAGES + 1):
        listed = json.loads(get(f"{repo}/{int(release['id'])}/assets?per_page=100&page={page}"))
        found |= {item["name"]: item["browser_download_url"] for item in listed}
        if len(listed) < 100:
            break
    return found


def newest_index(names) -> str:
    """The index that counts, or "" if there's none."""
    numbers = [(int(match[1]), name) for name in names if (match := INDEX.match(name))]
    return max(numbers)[1] if numbers else ""


def unpack(content: bytes, version: dict) -> bytes:
    """The original file, if it's exactly what the index says. Never unpacks more than that."""
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(content)) as file:
            original = file.read(version["size"] + 1)
    except (OSError, EOFError) as error:
        raise HistoryError(f"{version['file']} is damaged") from error
    if hashlib.sha256(original).hexdigest() != version["sha256"]:
        raise HistoryError(f"{version['file']} isn't the file in the index")
    return original


def missing_here(versions: list[dict]) -> list[dict]:
    """The shared versions this install lacks, by date.

    One with the same content as the version before or after it would show no change, so it's
    left out: an install notices a new version at its own time.
    """
    found = []
    for key in sorted({item["source"] for item in versions}):
        saved = Snapshot.objects.filter(source=key).values_list("ingested_at", "sha256")
        timeline = [(when, sha, None) for when, sha in saved]
        for item in versions:
            if item["source"] == key:
                timeline.append((datetime.fromisoformat(item["ingested_at"]), item["sha256"], item))
        timeline.sort(key=lambda entry: (entry[0], entry[2] is not None))
        before = ""
        for position, (_, sha, item) in enumerate(timeline):
            # The next of our own, unless another change comes first.
            after = timeline[position + 1] if position + 1 < len(timeline) else (None, "", {})
            if item is not None and sha != before and not (after[2] is None and after[1] == sha):
                found.append(item)
            elif item is not None:
                continue
            before = sha
    return sorted(found, key=lambda item: datetime.fromisoformat(item["ingested_at"]))


def newest_of_each(versions: list[dict]) -> set[str]:
    """The files that become their source's newest version here."""
    newest = {item["source"]: item for item in versions}
    return {
        item["file"]
        for item in newest.values()
        if not Snapshot.objects.filter(
            source=item["source"], ingested_at__gt=datetime.fromisoformat(item["ingested_at"])
        ).exists()
    }


def load(family: str) -> int | None:
    """Save every shared version this install lacks: all or none.

    Returns how many, or None if nothing is shared.
    """
    addresses = published(family)
    index = newest_index(addresses)
    if not index:
        return None
    versions = missing_here(read_index(get(addresses[index], MAX_INDEX), family))
    if absent := [item["file"] for item in versions if item["file"] not in addresses]:
        raise HistoryError(f"{len(absent)} files are missing, such as {absent[0]}")
    newest = newest_of_each(versions)
    # On the data volume, as it could be more than fits in memory. Everything is
    # fetched and checked first, so the database isn't held while downloading.
    with tempfile.TemporaryDirectory(dir=settings.DATA_DIR, prefix="history-") as folder:
        total = 0
        for item in versions:
            content = get(addresses[item["file"]], MAX_BYTES)
            unpack(content, item)
            total += len(content)
            if total > MAX_TOTAL:
                raise HistoryError("The shared history is too big")
            (Path(folder) / item["file"]).write_bytes(content)
        saved, now = 0, timezone.now()
        with transaction.atomic():
            for item in versions:
                content = unpack((Path(folder) / item["file"]).read_bytes(), item)
                saved += save(item, content, item["file"] in newest, now)
    logger.info("Shared history: saved %s versions of %s", saved, family)
    return saved


def save(item: dict, content: bytes, newest: bool, now: datetime) -> bool:
    key, when = item["source"], datetime.fromisoformat(item["ingested_at"])
    found = {"url": item["url"], "modified": item["source_modified"], "now": when}
    notes = []
    try:
        with transaction.atomic():
            if key in LGBF:
                # An older version's rows would only be removed again (storage.py).
                snapshot, notes = save_version(LGBF[key], content, keep_rows=newest, **found)
            else:
                name = item["file"].removesuffix(".gz")
                snapshot = lfr.save_version(key, content, name, **found)
    except (NotTheFile, ValueError) as error:
        logger.warning("Shared history: left out %s: %s", item["file"], error)
        return False
    Check.objects.create(
        source=key,
        checked_at=now,
        outcome=Check.Outcome.SAVED,
        snapshot=snapshot,
        detail=". ".join([f"From the shared history: first saved {when:%-d %b %Y}", *notes]),
    )
    return True


def start(family: str) -> bool:
    """Before a new install's first download. It must never stop the download itself."""
    if not settings.HISTORY_REPO or FAMILIES[family].saved().exists():
        return False
    try:
        return bool(load(family))
    except Exception as error:
        from accounts.outbox import notify

        logger.exception("Couldn't load the shared history of %s", family)
        notify("No shared history", f"{why(family, error)} You can try again on the Data page.")
        return False


def why(family: str, error: Exception) -> str:
    reason = str(error) if isinstance(error, HistoryError) else type(error).__name__
    return f"The shared {FAMILIES[family].title} files couldn't be fetched: {reason}."


def fetch() -> tuple[bool, str]:
    """When an administrator asks for it: (whether it worked, what to tell them)."""
    shared, added, failed = False, [], []
    for family, about in FAMILIES.items():
        try:
            saved = load(family)
        except Exception as error:  # the others can still be fetched
            logger.exception("Couldn't load the shared history of %s", family)
            failed.append(why(family, error))
            continue
        shared = shared or saved is not None
        if saved:
            added.append(f"{saved} {about.title}")
    if added:
        said = [f"Historic files added: {' and '.join(added)}."]
    elif failed:
        said = ["Nothing was changed."]
    else:
        said = [
            "You already have every shared file." if shared else "No historic files are shared yet."
        ]
    return not failed, " ".join([*failed, *said])
