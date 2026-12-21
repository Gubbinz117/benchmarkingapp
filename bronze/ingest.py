"""Fetch source files and append a full copy of any that changed."""

import csv
import gzip
import hashlib
import io
import json
import logging
import time
import urllib.error
import urllib.request
from datetime import date, datetime
from urllib.parse import urlsplit

import openpyxl
from django.db import transaction
from django.utils import timezone

from .models import Check, OriginalFile, Row, Snapshot
from .sources import HOST, PACKAGE_URL, SOURCES

logger = logging.getLogger(__name__)

MAX_BYTES = 200 * 1024 * 1024
ATTEMPTS = 3


def fetch(url: str) -> bytes:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != HOST:
        raise ValueError(f"Unexpected download address: {url}")
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                content = response.read(MAX_BYTES + 1)
                expected = response.headers.get("Content-Length")
            if len(content) > MAX_BYTES:
                raise ValueError("The file is larger than the 200 MB limit")
            if expected and len(content) != int(expected):
                raise OSError(f"Download cut short: {len(content)} of {expected} bytes")
            return content
        except OSError as error:
            client_error = isinstance(error, urllib.error.HTTPError) and error.code < 500
            if client_error or attempt == ATTEMPTS:
                raise
            time.sleep(2**attempt)
    raise AssertionError("unreachable")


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


def cell_text(value) -> str:
    if value is None:
        return ""
    return value.isoformat() if isinstance(value, date | datetime) else str(value)


def parse(content: bytes, file_format: str) -> tuple[str, list[str], list[list[str]]]:
    """Return (encoding, columns, rows) with every cell as text, nothing dropped."""
    if file_format == "xlsx":
        encoding = "xlsx"
        book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        if len(book.sheetnames) != 1:
            raise ValueError(f"Expected one sheet, found {book.sheetnames}")
        table = [[cell_text(v) for v in row] for row in book.worksheets[0].values]
    else:
        if content.lstrip()[:1] == b"<":
            raise ValueError("Got a web page instead of a CSV file")
        try:
            encoding, text = "utf-8", content.decode("utf-8-sig")
        except UnicodeDecodeError:
            encoding, text = "cp1252", content.decode("cp1252")
        table = list(csv.reader(io.StringIO(text, newline="")))
    if len(table) < 2:
        raise ValueError("The file has no data rows")
    return encoding, table[0], table[1:]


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
        encoding, columns, rows = parse(content, source.format)
        snapshot = Snapshot.objects.create(
            source=source.key,
            ingested_at=now,
            source_modified=resource.get("last_modified") or "",
            url=url,
            sha256=digest,
            size=len(content),
            encoding=encoding,
            columns=columns,
            row_count=len(rows),
        )
        OriginalFile.objects.create(snapshot=snapshot, content=gzip.compress(content, mtime=0))
        Row.objects.bulk_create(
            (
                Row(snapshot=snapshot, ingested_at=now, row_number=number, values=values)
                for number, values in enumerate(rows, start=1)
            ),
            batch_size=5000,
        )
        changed_columns = latest is not None and latest.columns != columns
        return Check.objects.create(
            source=source.key,
            checked_at=now,
            outcome=Check.Outcome.SAVED,
            snapshot=snapshot,
            detail="The columns changed" if changed_columns else "",
        )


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
