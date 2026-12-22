"""Save the Scottish Government's Local Financial Returns (LFR): council spending workbooks.

Each year has its own web page listing its workbooks, and there's no API. The collection page
lists the years, so a new one is found without guessing its address. File names change at every
revision, so files are known by their year and return, such as `lfr_2024-25_05`.

These workbooks have a sheet for each council, so only the original is saved, with no parsed
rows: silver reads what it needs from it. Notes and guidance are saved too, because the
blank return's page is replaced every year.
"""

import gzip
import hashlib
import io
import logging
import re
import zipfile
from dataclasses import dataclass
from datetime import datetime, time
from html.parser import HTMLParser
from pathlib import PurePosixPath
from urllib.parse import unquote_plus, urljoin, urlsplit

from django.db import transaction
from django.utils import timezone

from .ingest import download
from .models import Check, OriginalFile, Snapshot
from .parse import NotTheFile
from .schedule import is_due

logger = logging.getLogger(__name__)

SOURCE = "lfr"
HOST = "www.gov.scot"
COLLECTION = f"https://{HOST}/collections/local-government-finance-statistics/"
FORM = f"https://{HOST}/publications/local-financial-return/"
FIRST_YEAR = "2017-18"  # earlier years have only summary tables

RETURNS = {
    "00": "Services summary",
    "01": "Education",
    "01elc": "Early learning and childcare",
    "02": "Culture, sport and parks",
    "03": "Social work",
    "05": "Roads and transport",
    "06": "Environment",
    "07": "Planning and economic development",
    "09": "Central services",
    "10": "Memorandum items",
    "12": "Council Tax account",
    "20": "Housing outside the housing account",
    "22": "Trading services",
    "23": "Reserves",
    "24": "Pensions",
    "a0": "Accounts",
    "ag": "Agency grants",
    "cr": "Capital",
    "ss": "Support services",
    "form": "Blank return",
    "form24": "Blank return for pensions",
    "guidance": "Guidance",
    "timeseries": "Notes on comparing years",
}
EARLY = ("form", "form24", "guidance")  # out before the year has a page of its own
YEAR_PAGE = re.compile(
    r"/publications/scottish-local-government-finance-statistics-(?:slgfs-)?(20\d\d-\d\d)-workbooks/?$"
)
YEAR = re.compile(r"20\d\d-\d\d")
FILE = re.compile(r"\.(xlsx|xlsm|xls|ods|csv|pdf|docx?|zip)$", re.IGNORECASE)


@dataclass(frozen=True)
class Document:
    key: str
    title: str
    url: str


class Links(HTMLParser):
    """Every link on a page, with its words."""

    def __init__(self, page: str):
        super().__init__()
        self.found, self.open = [], None
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        if tag == "a" and (href := dict(attrs).get("href")):
            self.open = [href, ""]

    def handle_data(self, data):
        if self.open:
            self.open[1] += data

    def handle_endtag(self, tag):
        if tag == "a" and self.open:
            self.found.append((self.open[0], " ".join(self.open[1].split())))
            self.open = None


def file_name(url: str) -> str:
    """The published file's name. The site encodes it twice."""
    return PurePosixPath(unquote_plus(unquote_plus(urlsplit(url).path))).name


def which_return(name: str) -> str:
    """The return a file holds, by its name, or "" if it isn't one we know."""
    text = re.sub(r"[^a-z0-9]+", " ", YEAR.sub(" ", name).casefold())
    if "time series" in text:
        return "timeseries"
    if "guidance" in text:
        return "guidance"
    code = re.search(r"\blfr (\d\d|a0|ag|cr|ss)\b", text)
    if "blank return" in text:
        return "form24" if code and code[1] == "24" else "form"
    if code:
        return "01elc" if code[1] == "01" and re.search(r"\belc\b", text) else code[1]
    return "cr" if re.search(r"\bcr ?final\b", text) else ""


def fallback(name: str) -> str:
    """A steady name for an unknown file: without its date, type or revision."""
    text = re.split(r"\b(?:revised|published)\b", FILE.sub("", name).casefold())[0]
    return "other-" + re.sub(r"[^a-z0-9]+", "-", YEAR.sub(" ", text)).strip("-")[:30]


def year_pages(page: str) -> dict[str, str]:
    found = {}
    for href, _ in Links(page).found:
        url = urljoin(COLLECTION, href)
        if (match := YEAR_PAGE.search(urlsplit(url).path)) and match[1] >= FIRST_YEAR:
            found[match[1]] = url.rstrip("/") + "/"
    return found


def documents(page: str, page_url: str, year: str = "") -> list[Document]:
    """The files a page offers. Without a year, as for the blank return, their names give it."""
    urls = {}
    for href, words in Links(page).found:
        url = urljoin(page_url, href)
        if FILE.search(file_name(url)):
            urls[url] = urls.get(url) or words
    named = []
    for url, words in urls.items():
        name = file_name(url)
        match = YEAR.search(name) or YEAR.search(words)
        if of_year := year or (match and match[0]):
            named.append((of_year, which_return(name) or which_return(words), name, url))
    counts = [(of_year, code) for of_year, code, _, _ in named]
    return [
        Document(
            # Two files that look like the same return are both kept, under their own names.
            f"lfr_{y}_{code if code and counts.count((y, code)) == 1 else fallback(name)}",
            name,
            url,
        )
        for y, code, name, url in named
    ]


def check_whole(content: bytes, name: str) -> str:
    """The file's type, or an error if it's damaged or something else."""
    kind = FILE.search(name)[1].lower()
    if content.lstrip()[:1] == b"<":
        raise NotTheFile("Got a web page instead of the file")
    if kind == "pdf":
        if content[:5] != b"%PDF-" or b"%%EOF" not in content[-2048:]:
            raise ValueError("The PDF file is damaged")
    elif kind in ("xlsx", "xlsm", "docx", "ods", "zip"):
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                broken = archive.testzip()
        except zipfile.BadZipFile:
            broken = name
        if broken:
            raise ValueError("The file is damaged")
    return kind


def save(document: Document, now: datetime) -> bool:
    """Save the file if it's new or has changed."""
    latest = Snapshot.objects.filter(source=document.key).first()
    since = latest.source_modified if latest and latest.url == document.url else ""
    content, modified = download(document.url, HOST, since)
    if content is None:  # the site says it hasn't changed
        return False
    digest = hashlib.sha256(content).hexdigest()
    if latest and latest.sha256 == digest:
        return False
    with transaction.atomic():
        snapshot = save_version(
            document.key, content, document.title, url=document.url, modified=modified, now=now
        )
        Check.objects.create(
            source=document.key, checked_at=now, outcome=Check.Outcome.SAVED, snapshot=snapshot
        )
    return True


def save_version(
    key: str,
    content: bytes,
    name: str,
    *,
    url: str,
    modified: str,
    now: datetime,
    stored: bytes | None = None,
) -> Snapshot:
    """Save a file as the version found at `now`. Raise ValueError if it isn't whole. `stored`
    is what to keep instead, with details removed (removal.py); the checksum is the download's."""
    kind = check_whole(content, name)
    with transaction.atomic():
        snapshot = Snapshot.objects.create(
            source=key,
            ingested_at=now,
            source_modified=modified,
            url=url,
            sha256=hashlib.sha256(content).hexdigest(),
            size=len(content),
            encoding=kind,
            columns=[],
            row_count=0,
        )
        kept = content if stored is None else stored
        OriginalFile.objects.create(snapshot=snapshot, content=gzip.compress(kept, mtime=0))
    return snapshot


def read_page(url: str) -> str:
    content, _ = download(url, HOST)
    return content.decode("utf-8", "replace")


def find_documents(problems: list[str]) -> list[Document]:
    pages = {**year_pages(read_page(COLLECTION)), "": FORM}
    known = Snapshot.objects.filter(source__startswith="lfr_").values_list("source", flat=True)
    years = {key.split("_")[1] for key in known if key.split("_")[2] not in EARLY}
    if gone := years - set(pages):
        problems.append(f"No longer listed: {', '.join(sorted(gone))}")
    if len(pages) == 1:
        problems.append("The collection page lists no years, so its layout may have changed")
    found = []
    for year, url in pages.items():
        name = year or "the blank return"
        try:
            listed = documents(read_page(f"{url}documents/"), url, year)
        except Exception as error:
            logger.exception("LFR: couldn't read the page for %s", name)
            problems.append(f"Couldn't read the page for {name} ({type(error).__name__})")
            continue
        if not listed:
            problems.append(f"No files found on the page for {name}")
        found += listed
    return found


def ingest() -> Check:
    """Save every new or changed file. One failure doesn't stop the others.

    Each saved version has its own check, and the whole run has one under "lfr", which says
    what went wrong. Listing over 100 unchanged files every day would only fill the database.
    """
    now, problems, saved = timezone.now(), [], 0
    try:
        found = find_documents(problems)
    except Exception as error:
        logger.exception("LFR: couldn't read the list of years")
        problems.append(f"Couldn't read the list of years ({type(error).__name__})")
        found = []
    for document in found:
        try:
            saved += save(document, now)
        except Exception as error:
            logger.exception("LFR: couldn't save %s", document.key)
            problems.append(f"{document.title}: {type(error).__name__}: {error}")
    outcome = Check.Outcome.SAVED if saved else Check.Outcome.UNCHANGED
    detail = [f"{saved} new or changed files"] if saved else []
    if problems:
        outcome = Check.Outcome.FAILED
        shown = problems[:5]
        if len(problems) > 5:
            shown.append(f"and {len(problems) - 5} more")
        detail += shown
    check = Check.objects.create(
        source=SOURCE, checked_at=now, outcome=outcome, detail=". ".join(detail)
    )
    logger.info("Ingest lfr: %s %s", outcome, check.detail)
    return check


def due(now: datetime, daily_at: time) -> bool:
    return is_due(Check.objects.filter(source=SOURCE).first(), now, daily_at)


def years() -> list[dict]:
    """What's saved, newest year first, for the Data page."""
    found: dict[str, dict[str, list[Snapshot]]] = {}
    for snapshot in Snapshot.objects.filter(source__startswith="lfr_"):
        _, year, code = snapshot.source.split("_", 2)
        found.setdefault(year, {}).setdefault(code, []).append(snapshot)
    order = list(RETURNS)
    result = []
    for year in sorted(found, reverse=True):
        files = [
            {
                "code": code,
                "known": code in RETURNS,
                "title": RETURNS.get(code) or file_name(versions[0].url),
                "versions": versions,
            }
            for code, versions in found[year].items()
        ]
        files.sort(key=lambda f: order.index(f["code"]) if f["known"] else len(order))
        result.append(
            {
                "year": year,
                "files": files,
                "saved": max(f["versions"][0].ingested_at for f in files),
                "unknown": sum(not f["known"] for f in files),
                # The blank return comes out long before the year's figures.
                "figures": any(f["code"] not in EARLY for f in files),
            }
        )
    return result
