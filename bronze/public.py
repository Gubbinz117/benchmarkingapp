"""Save the other public sources' files: each one whole, as published, when it changes.

Each file has a lasting key, such as `phs_cd_council`, and a way to find its current address.
Only the original is saved, with no parsed rows: silver reads it by its source's rule pack
(`silver/tidy.py`). One check a day for each source covers all its files, and one failure
stops only that file. Downloads go only to the hosts listed here.
"""

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import datetime, time
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit

from django.db import transaction
from django.utils import timezone

from .ingest import download
from .lfr import FILE, save_version
from .models import Check, Snapshot
from .schedule import is_due

logger = logging.getLogger(__name__)

PHS = "www.opendata.nhs.scot"
SHR = "shrpublicdata.blob.core.windows.net"


@dataclass(frozen=True)
class Ckan:
    """A file on a CKAN site, found by its resource id, which stays when the file is replaced."""

    host: str
    resource: str

    def address(self) -> tuple[str, str]:
        url = f"https://{self.host}/api/3/action/resource_show?id={self.resource}"
        content, _ = download(url, self.host)
        result = json.loads(content)["result"]
        return result["url"], str(result.get("last_modified") or result.get("created") or "")


@dataclass(frozen=True)
class Fixed:
    """A file whose address never changes. Its server says when it last changed."""

    host: str
    path: str

    def address(self) -> tuple[str, str]:
        return f"https://{self.host}{self.path}", ""


@dataclass(frozen=True)
class PublicFile:
    key: str
    source: str
    title: str
    find: Ckan | Fixed


FILES = (
    PublicFile("phs_cd_council", "phs", "Child development: councils",
               Ckan(PHS, "018ba0e1-6562-43bb-82c5-97b6c6cc22d8")),
    PublicFile("phs_cd_sex", "phs", "Child development: by sex",
               Ckan(PHS, "147938f4-9f1a-4222-91d1-d52c11905ac5")),
    PublicFile("phs_cd_simd", "phs", "Child development: by deprivation",
               Ckan(PHS, "2e3b17f3-410e-4b4b-89ba-dd2911ef2f37")),
    PublicFile("phs_cd_age", "phs", "Child development: by age at review",
               Ckan(PHS, "c43f3073-296d-498f-88cd-6de3719a7e3e")),
    PublicFile("phs_dd_beddays", "phs", "Delayed discharge bed days, from July 2016",
               Ckan(PHS, "513d2d71-cf73-458e-8b44-4fa9bccbf50a")),
    PublicFile("phs_dd_beddays_old", "phs", "Delayed discharge bed days, to June 2016",
               Ckan(PHS, "2a07d2e2-fa0b-4bf7-8a49-36db4ca5f35e")),
    PublicFile("phs_dd_census", "phs", "Delayed discharges on census day",
               Ckan(PHS, "0924cb38-25e6-431f-b144-7e30ab4a1a0b")),
    PublicFile("shr_charter", "shr", "Charter returns, every landlord and year",
               Fixed(SHR, "/csv/charter_all_years.csv")),
)  # fmt: skip
SOURCES = {"phs": "Public Health Scotland", "shr": "Scottish Housing Regulator"}


def files_of(source: str) -> list[PublicFile]:
    return [item for item in FILES if item.source == source]


def name_of(url: str) -> str:
    return unquote(PurePosixPath(urlsplit(url).path).name)


def save(item: PublicFile, now: datetime) -> bool:
    """Save the file if it's new or has changed. Raises if it can't be fetched or is damaged."""
    url, _ = item.find.address()
    if not FILE.search(name_of(url)):
        raise ValueError(f"The address doesn't name a known type of file: {name_of(url)[:60]}")
    latest = Snapshot.objects.filter(source=item.key).first()
    since = latest.source_modified if latest and latest.url == url else ""
    content, modified = download(url, item.find.host, since)  # never another host
    if content is None:
        return False
    if latest and latest.sha256 == hashlib.sha256(content).hexdigest():
        return False
    with transaction.atomic():
        snapshot = save_version(
            item.key, content, name_of(url), url=url, modified=modified, now=now
        )
        Check.objects.create(
            source=item.key, checked_at=now, outcome=Check.Outcome.SAVED, snapshot=snapshot
        )
    return True


def ingest(source: str) -> Check:
    """Save every new or changed file of one source, with one check for the whole run."""
    now, problems, saved = timezone.now(), [], 0
    for item in files_of(source):
        try:
            saved += save(item, now)
        except Exception as error:
            logger.exception("%s: couldn't save %s", source, item.key)
            problems.append(f"{item.title}: {type(error).__name__}: {str(error)[:200]}")
    outcome = Check.Outcome.SAVED if saved else Check.Outcome.UNCHANGED
    detail = [f"{saved} new or changed files"] if saved else []
    if problems:
        outcome = Check.Outcome.FAILED
        detail += problems[:5] + ([f"and {len(problems) - 5} more"] if len(problems) > 5 else [])
    check = Check.objects.create(
        source=source, checked_at=now, outcome=outcome, detail=". ".join(detail)
    )
    logger.info("Ingest %s: %s %s", source, outcome, check.detail)
    return check


def due(now: datetime, daily_at: time) -> list[str]:
    return [s for s in SOURCES if is_due(Check.objects.filter(source=s).first(), now, daily_at)]
