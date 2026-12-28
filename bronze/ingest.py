"""Fetch source files and append a full copy of any that changed."""

import gzip
import hashlib
import json
import logging
import time
import urllib.error
import urllib.request
from datetime import datetime
from urllib.parse import urlsplit

from django.db import transaction
from django.utils import timezone

from .models import Check, OriginalFile, Row, Snapshot
from .parse import find_table, normalise, parse
from .sources import HOST, PACKAGE_URL, SOURCES

logger = logging.getLogger(__name__)

MAX_BYTES = 200 * 1024 * 1024
ATTEMPTS = 3
# Some sites (NRS) refuse Python's own name. A plain one of our own, never a browser's.
AGENT = "open-data-fetcher/1.0"


def download(url: str, host: str, since: str = "") -> tuple[bytes | None, str]:
    """(content, when the site says it changed). No content if it hasn't changed `since` then."""
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != host:
        raise ValueError(f"Unexpected download address: {url}")
    headers = {"User-Agent": AGENT} | ({"If-Modified-Since": since} if since else {})
    request = urllib.request.Request(url, headers=headers)
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                content = response.read(MAX_BYTES + 1)
                expected = response.headers.get("Content-Length")
                modified = response.headers.get("Last-Modified") or ""
            if len(content) > MAX_BYTES:
                raise ValueError("The file is larger than the 200 MB limit")
            if expected and len(content) != int(expected):
                raise OSError(f"Download cut short: {len(content)} of {expected} bytes")
            return content, modified
        except OSError as error:
            code = error.code if isinstance(error, urllib.error.HTTPError) else 500
            if code == 304 and since:
                return None, since
            # Which address, in the traceback of whoever couldn't do without it. A missing page
            # (4xx) is often expected, such as next year's not published yet, so it isn't logged
            # here; a server fault or no answer is, at each try.
            if f"Address: {url}" not in getattr(error, "__notes__", []):
                error.add_note(f"Address: {url}")
            if code < 500:
                raise
            logger.warning("Download %s, try %s of %s: %s", url, attempt, ATTEMPTS, describe(error))
            if attempt == ATTEMPTS:
                raise
            time.sleep(2**attempt)
    raise AssertionError("unreachable")


def describe(error: BaseException) -> str:
    """An error in words for a log: its kind, its message and, for a network error, its cause."""
    text = f"{type(error).__name__}: {error}"
    reason = getattr(error, "reason", None)
    if reason is not None and str(reason) not in text:
        text += f" ({reason})"
    return text[:500]


def fetch(url: str) -> bytes:
    return download(url, HOST)[0]


def fetch_resources() -> dict[str, dict]:
    """Current details of every file in the dataset, by resource id."""
    package = json.loads(fetch(PACKAGE_URL))
    return {resource["id"]: resource for resource in package["result"]["resources"]}


def find_resource(source, resources: dict) -> tuple[dict, str]:
    """The file's details, and a note if it had to be found by name.

    Files are found by the rule pack's id, then the one in sources.py, then by a title or
    file name the pack knows, because a file republished under a new id would otherwise
    stop updating.
    """
    from silver import packs

    rules = (packs.current(source.key) or {}).get("files", {}).get(source.key, {})
    for resource_id in (rules.get("resource_id"), source.resource_id):
        if resource_id in resources:
            return resources[resource_id], ""
    titles = {title.casefold() for title in rules.get("titles", [])}
    names = {name.casefold() for name in rules.get("file_names", [])}
    found = [
        resource
        for resource in resources.values()
        if str(resource.get("name", "")).casefold() in titles
        or str(resource.get("url", "")).rsplit("/", 1)[-1].casefold() in names
    ]
    if len(found) == 1:
        return found[0], "Found by its name: the file's id on Spatial Hub changed"
    if found:
        raise LookupError("The file's id changed, and more than one file has its name")
    raise LookupError("The file is no longer listed on Spatial Hub")


def known_names(source_key: str, latest: Snapshot | None) -> set[str]:
    """Every column name the rules or the last version know, for finding the header."""
    from silver import automap, packs
    from silver.mappings import BY_SOURCE
    from silver.models import MappingChoice

    mapping, pack = BY_SOURCE[source_key], packs.current(source_key)
    names = [*mapping.drop, *packs.dropped(pack, source_key), *(latest.columns if latest else [])]
    for column in mapping.columns:
        names += automap.known_names(mapping, column, pack)
    choice = MappingChoice.objects.filter(source=source_key).first()
    chosen = {key for key in choice.targets.values() if key} if choice else set()
    return ({normalise(name) for name in names} | chosen) - {""}


def ingest_source(source, resource: dict, now: datetime) -> Check:
    url = resource["url"]
    content = fetch(url)
    digest = hashlib.sha256(content).hexdigest()
    # The write lock is held from here, so two runs can't save the same version.
    with transaction.atomic():
        latest = Snapshot.objects.filter(source=source.key).first()
        if latest and latest.sha256 == digest:
            return Check.objects.create(
                source=source.key,
                checked_at=now,
                outcome=Check.Outcome.UNCHANGED,
                snapshot=latest,
            )
        snapshot, notes = save_version(
            source, content, url=url, modified=resource.get("last_modified") or "", now=now
        )
        return Check.objects.create(
            source=source.key,
            checked_at=now,
            outcome=Check.Outcome.SAVED,
            snapshot=snapshot,
            detail=". ".join(notes),
        )


def save_version(
    source, content: bytes, *, url: str, modified: str, now: datetime, keep_rows: bool = True
) -> tuple[Snapshot, list[str]]:
    """Save a file as the version found at `now`, and say what's different about it."""
    with transaction.atomic():
        latest = Snapshot.objects.filter(source=source.key, ingested_at__lt=now).first()
        place = find_table(content, source.format, known_names(source.key, latest))
        encoding, columns, rows = parse(content, source.format, place)
        snapshot = Snapshot.objects.create(
            source=source.key,
            ingested_at=now,
            source_modified=modified,
            url=url,
            sha256=hashlib.sha256(content).hexdigest(),
            size=len(content),
            encoding=encoding,
            columns=columns,
            row_count=len(rows),
            place=place,
        )
        OriginalFile.objects.create(snapshot=snapshot, content=gzip.compress(content, mtime=0))
        if keep_rows:
            Row.objects.bulk_create(
                (
                    Row(snapshot=snapshot, ingested_at=now, row_number=number, values=values)
                    for number, values in enumerate(rows, start=1)
                ),
                batch_size=5000,
            )
        notes = ["The columns changed"] if latest and latest.columns != columns else []
        if place and (latest is None or latest.place != place):
            sheet = f' of the sheet "{place["sheet"]}"' if place["sheet"] else ""
            notes.append(f"The table starts on line {place['line']}{sheet}")
        return snapshot, notes


def ingest(sources=SOURCES) -> list[Check]:
    """Check each source. One failure is recorded and doesn't stop the others."""
    now = timezone.now()  # one stamp for the whole run, so its files can be matched up
    resources, lookup_error = {}, None
    try:
        resources = fetch_resources()
    except Exception as error:
        logger.exception("Could not read the Spatial Hub dataset")
        lookup_error = error

    checks = []
    for source in sources:
        try:
            if lookup_error:
                raise lookup_error
            resource, note = find_resource(source, resources)
            check = ingest_source(source, resource, now)
            if note:
                check.detail = f"{check.detail}. {note}" if check.detail else note
                check.save(update_fields=["detail"])
        except Exception as error:
            if error is not lookup_error:
                logger.exception("Ingesting %s failed", source.key)
            check = Check.objects.create(
                source=source.key,
                checked_at=now,
                outcome=Check.Outcome.FAILED,
                detail=f"{type(error).__name__}: {error}",
            )
        logger.info("Ingest %s: %s %s", source.key, check.outcome, check.detail)
        checks.append(check)
    return checks
