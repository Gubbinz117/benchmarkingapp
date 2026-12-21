"""Shared history (docs/COLLECTOR.md): earlier versions of the published files, for new installs.

Each family of files has one GitHub release, tagged `history-<family>`: every original gzipped,
and a numbered `index-<n>.json` that lists them, of which the highest counts. The collector
adds to it (`silver/share.py`). A new install loads it once, before its first download,
because figures are compared with the version saved before them. It needs no token.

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
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .ingest import MAX_BYTES, save_version
from .models import Check, Snapshot
from .parse import NotTheFile
from .sources import HOST, SOURCES

logger = logging.getLogger(__name__)

FORMAT = 1
FAMILIES = {"lgbf": {source.key: source for source in SOURCES}}
INDEX = re.compile(r"^index-(\d+)\.json$")
FILE = re.compile(r"^[a-z0-9_]+-\d{8}T\d{6}-[0-9a-f]{8}\.(?:csv|xlsx)\.gz$")
SHA = re.compile(r"^[0-9a-f]{64}$")
MAX_TOTAL = 2 * 1024 * 1024 * 1024
MAX_PAGES = 10
ATTEMPTS = 3


class HistoryError(Exception):
    """The shared history can't be used."""


def read_index(content: bytes, family: str) -> list[dict]:
    """The versions an index lists, oldest first. Raise HistoryError if anything is odd."""
    try:
        index = json.loads(content)
        if index["format"] != FORMAT or index["source"] != family:
            raise HistoryError("The history's index is for another version of the app")
        versions = index["versions"]
        for version in versions:
            when = datetime.fromisoformat(version["ingested_at"])
            source = FAMILIES[family][version["source"]]
            address = urlsplit(version["url"])
            fine = (
                timezone.is_aware(when)
                and when <= timezone.now()
                and address.scheme == "https"
                and address.hostname == HOST
                and len(version["url"]) <= 500
                and SHA.match(version["sha256"])
                and FILE.match(version["file"])
                and version["format"] == source.format
                and isinstance(version["size"], int)
                and 0 < version["size"] <= MAX_BYTES
                and isinstance(version["source_modified"], str)
                and len(version["source_modified"]) <= 50
            )
            if not fine:
                raise HistoryError("The history's index has an entry that isn't allowed")
        return sorted(versions, key=lambda item: datetime.fromisoformat(item["ingested_at"]))
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise HistoryError(f"The history's index can't be read: {type(error).__name__}") from None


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


def wanted(family: str = "lgbf") -> bool:
    """Only for an install with nothing saved yet: versions must be saved in order."""
    if not settings.HISTORY_REPO:
        return False
    return not Snapshot.objects.filter(source__in=FAMILIES[family]).exists()


def load(family: str = "lgbf") -> int:
    """Save every shared version of a family's files: all or none. Returns how many."""
    addresses = published(family)
    index = newest_index(addresses)
    if not index:
        return 0
    versions = read_index(get(addresses[index]), family)
    if missing := [item["file"] for item in versions if item["file"] not in addresses]:
        raise HistoryError(f"{len(missing)} files are missing, such as {missing[0]}")
    newest = {item["source"]: item["file"] for item in versions}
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
        with transaction.atomic():
            if not wanted(family):
                return 0
            saved = 0
            for item in versions:
                content = unpack((Path(folder) / item["file"]).read_bytes(), item)
                saved += save(item, content, FAMILIES[family], newest)
    logger.info("Shared history: saved %s versions of %s", saved, family)
    return saved


def save(item: dict, content: bytes, sources: dict, newest: dict[str, str]) -> bool:
    source, when = sources[item["source"]], datetime.fromisoformat(item["ingested_at"])
    try:
        with transaction.atomic():
            snapshot, notes = save_version(
                source,
                content,
                url=item["url"],
                modified=item["source_modified"],
                now=when,
                # An older version's rows would only be removed again (storage.py).
                keep_rows=newest[source.key] == item["file"],
            )
    except (NotTheFile, ValueError) as error:
        logger.warning("Shared history: left out %s: %s", item["file"], error)
        return False
    Check.objects.create(
        source=source.key,
        checked_at=when,
        outcome=Check.Outcome.SAVED,
        snapshot=snapshot,
        detail=". ".join(["From the shared history", *notes]),
    )
    return True


def start() -> bool:
    """Before a new install's first download. It must never stop the download itself."""
    if not wanted():
        return False
    try:
        return bool(load())
    except Exception as error:
        from accounts.outbox import notify

        logger.exception("Couldn't load the shared history")
        reason = str(error) if isinstance(error, HistoryError) else type(error).__name__
        notify("No shared history", f"Starting with today's files instead. {reason}")
        return False
