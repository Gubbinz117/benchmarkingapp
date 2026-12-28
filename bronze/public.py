"""Save the other public sources' files: each one whole, as published, when it changes.

Each file has a lasting key, such as `phs_cd_council`, and a way to find its current address.
Only the original is saved, with no parsed rows: silver reads it by its source's rule pack
(`silver/tidy.py`). One check a day for each source covers all its files, and one failure
stops only that file. Downloads go only to the hosts listed here.
"""

import hashlib
import html
import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, time
from pathlib import PurePosixPath
from urllib.parse import unquote, urljoin, urlsplit

from django.db import transaction
from django.utils import timezone

from . import removal
from .ingest import download
from .lfr import FILE, save_version
from .models import Check, Snapshot
from .schedule import is_due

logger = logging.getLogger(__name__)

PHS = "www.opendata.nhs.scot"
PHS_SITE = "publichealthscotland.scot"
SHR = "shrpublicdata.blob.core.windows.net"
SHR_SITE = "www.housingregulator.gov.scot"
SEPA = "www.sepa.org.uk"
NRS = "www.nrscotland.gov.uk"
NOMIS = "www.nomisweb.co.uk"
GOV_SCOT = "www.gov.scot"
GOV_UK = "www.gov.uk"
OFCOM = "www.ofcom.org.uk"
GOV_UK_FILES = "assets.publishing.service.gov.uk"
WASTE_DATA = (
    "/dataset/generation_and_management_of_household_waste/resource/"
    "0cf5395e-4ccf-48ab-9d4c-c8a8162ef021/download"
)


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
    """A file whose address never changes. Its server says when it last changed. `name` is the
    file's name where the address doesn't give one (".../download")."""

    host: str
    path: str
    name: str = ""

    def address(self) -> tuple[str, str]:
        return f"https://{self.host}{self.path}", ""


@dataclass(frozen=True)
class Linked:
    """A file linked from a page under a title that stays while its address changes.

    The link is found by its words, as the rules find columns: `title` is the whole title, or
    with `starts`, how it begins (such as a stock dataset whose years grow). No link, or more
    than one, and nothing is fetched: never a guess. The file must be on the page's own host.
    """

    host: str
    page: str
    title: str
    starts: bool = False
    # With "{year}" in the title: the newest of this year and the `years` before it that's linked.
    years: int = 0
    split: bool = False  # {year} is "2025-26"

    def address(self) -> tuple[str, str]:
        page = f"https://{self.host}{self.page}"
        content, _ = download(page, self.host)
        now = timezone.localdate().year
        titles = [self.title.format(year=year_label(y, self.split))
                  for y in range(now, now - self.years - 1, -1)]  # fmt: skip
        for title in titles:
            found = set()
            wanted = title_words(title)
            for href, text in links(content.decode("utf-8", "replace")):
                name = title_words(link_title(text))
                if name == wanted or (self.starts and name.startswith(wanted)):
                    found.add(urljoin(page, href))
            if found or not self.years:
                break
        if len(found) != 1:
            raise ValueError(f"{len(found)} links on the page are titled {title!r}")
        url = found.pop()
        if urlsplit(url).hostname != self.host:
            raise ValueError(f"The link leads to another site: {url[:80]}")
        return url, ""


def year_label(year: int, split: bool) -> str:
    """2025, or with `split` the year it starts: 2025-26."""
    return f"{year}-{(year + 1) % 100:02d}" if split else str(year)


def titled(text: str, starts: str, has: str) -> bool:
    """A title that begins with `starts` and holds `has` somewhere, as whole words."""
    words = f" {plain_words(text)} "
    return words.startswith(f" {plain_words(starts)} ") and f" {plain_words(has)} " in words


@dataclass(frozen=True)
class Collected:
    """A file on the newest year's page that a collection page links. For publications whose
    pages are named in ways that can't be foreseen ("No. 8: 2026 edition"): the page's link
    title begins `page` and holds `page_year` with the year; its documents page links the file
    under a title that begins `file` and holds `file_has`. Years from this one back `years`;
    no page, or a page without the file yet, is passed over; two of either, and nothing."""

    host: str
    collection: str
    page: str
    page_year: str | tuple
    file: str
    file_has: str
    years: int = 2
    split: bool = False

    def address(self) -> tuple[str, str]:
        listing, _ = download(f"https://{self.host}{self.collection}", self.host)
        found_links = links(listing.decode("utf-8", "replace"))
        now = timezone.localdate().year
        for year in range(now, now - self.years - 1, -1):
            # `page_year` may be a few ways of writing it; {long} is "2025/2026".
            ways = (self.page_year,) if isinstance(self.page_year, str) else self.page_year
            wanted = [way.format(year=year_label(year, self.split), long=f"{year} {year + 1}")
                      for way in ways]  # fmt: skip
            pages = {
                urljoin(f"https://{self.host}{self.collection}", href)
                for href, text in found_links
                if any(titled(link_title(text), self.page, w) for w in wanted)
            }
            if len(pages) > 1:
                raise ValueError(f"{len(pages)} pages are titled {self.page!r}, {wanted[0]!r}")
            if not pages:
                continue
            page = pages.pop().rstrip("/") + "/documents/"
            if urlsplit(page).hostname != self.host:
                raise ValueError(f"The page is on another site: {page[:80]}")
            content, _ = download(page, self.host)
            files = {
                urljoin(page, href)
                for href, text in links(content.decode("utf-8", "replace"))
                if titled(link_title(text), self.file, self.file_has)
            }
            if len(files) > 1:
                raise ValueError(f"{len(files)} files are titled {self.file!r}, {self.file_has!r}")
            if files:
                url = files.pop()
                if urlsplit(url).hostname != self.host:
                    raise ValueError(f"The link leads to another site: {url[:80]}")
                return url, ""
        raise ValueError(f"No page of the last {self.years + 1} years links {self.file!r}")


@dataclass(frozen=True)
class Yearly:
    """A file a year, each linked from a page as `title` and its year ("Household Waste data
    tables 2025"). Each year is saved as its own file, `<key>_<year>`, so a new year is saved
    when it appears; the source's rules say how to read it. A year linked twice to different
    files, or no year at all, and nothing is fetched. With `split`, years like "2025-26", saved
    by the year they start; with `after`, words may follow the year ("2024-25 - Corrected 2nd
    March 2026"); with `since`, earlier years (in another layout) are left alone."""

    host: str
    page: str
    title: str
    split: bool = False
    since: int = 0
    after: bool = False

    def addresses(self) -> dict[str, str]:
        page = f"https://{self.host}{self.page}"
        content, _ = download(page, self.host)
        wanted = plain_words(self.title)
        year = (
            r"(?:19|20)\d\d"
            + (r" \d\d" if self.split else "")
            + (r"(?: .*)?" if self.after else "")
        )
        found: dict[str, set[str]] = {}
        for href, text in links(content.decode("utf-8", "replace")):
            name = plain_words(link_title(text))
            rest = name[len(wanted) :].strip()
            if (
                name.startswith(f"{wanted} ")
                and re.fullmatch(year, rest)
                and int(rest[:4]) >= self.since
            ):
                found.setdefault(rest[:4], set()).add(urljoin(page, href))
        if not found:
            raise ValueError(f"No links on the page are titled {self.title!r} and a year")
        if twice := sorted(year for year, urls in found.items() if len(urls) > 1):
            raise ValueError(f"{self.title!r} {twice[0]} links to two files")
        for urls in found.values():
            url = next(iter(urls))
            if urlsplit(url).hostname != self.host:
                raise ValueError(f"The link leads to another site: {url[:80]}")
        return {year: urls.pop() for year, urls in sorted(found.items())}


@dataclass(frozen=True)
class Nomis:
    """A query of a Nomis dataset, every month since its first, saved as one CSV. Nomis gives at
    most 25,000 rows an answer, so the answer comes in pages, joined in order under one header.
    The dataset says when it was last updated, so nothing is fetched until it is again; a date
    that changes while the pages come, or a page that doesn't fit, and nothing is saved."""

    dataset: str
    query: str
    name: str
    host: str = NOMIS
    PAGE = 25_000
    MAX_PAGES = 80

    def updated(self) -> str:
        url = f"https://{self.host}/api/v01/dataset/{self.dataset}.def.sdmx.json"
        content, _ = download(url, self.host)
        family = json.loads(content)["structure"]["keyfamilies"]["keyfamily"][0]
        notes = {a["annotationtitle"]: a["annotationtext"]
                 for a in family["annotations"]["annotation"]}  # fmt: skip
        return str(notes["LastUpdated"])

    def address(self) -> tuple[str, str]:
        query = f"{self.query}&date=first-latest"
        return f"https://{self.host}/api/v01/dataset/{self.dataset}.data.csv?{query}", ""

    def fetch(self, since: str) -> tuple[bytes | None, str]:
        updated = self.updated()
        if since and updated == since:
            return None, since
        url, _ = self.address()
        header, lines = b"", []
        for page in range(self.MAX_PAGES):
            content, _ = download(
                f"{url}&recordoffset={page * self.PAGE}&recordlimit={self.PAGE}", self.host
            )
            first, _, rest = content.partition(b"\n")
            if not first.startswith(b'"'):
                raise ValueError("Nomis didn't answer with a table")
            if header and first != header:
                raise ValueError("A page's columns differ from the first page's")
            header = first
            rows = [line for line in rest.split(b"\n") if line.strip()]
            lines += rows
            if len(rows) < self.PAGE:
                break
        else:
            raise ValueError(f"More than {self.MAX_PAGES} pages")
        if self.updated() != updated:
            raise ValueError("Nomis updated the dataset while it was fetched: next time")
        return header + b"\n" + b"\n".join(lines) + b"\n", updated


@dataclass(frozen=True)
class Newest:
    """The newest year's file, linked from a page with the year in its address. Years are tried
    from this one back; a year whose page doesn't link the file yet (a report first, its tables
    later) is passed over. `page` and `title` hold {year}."""

    host: str
    page: str
    title: str
    split: bool = False  # {year} is "2025-26"
    YEARS = 4

    def address(self) -> tuple[str, str]:
        for year in range(timezone.now().year, timezone.now().year - self.YEARS, -1):
            label = f"{year}-{(year + 1) % 100:02d}" if self.split else year
            path = self.page.format(year=label)
            try:
                url, _ = Linked(self.host, path, self.title.format(year=label)).address()
            except ValueError as error:
                if not str(error).startswith("0 links"):
                    raise
                continue
            except OSError as error:
                if getattr(error, "code", 0) != 404:
                    raise
                continue
            return url, ""
        raise ValueError(f"No page of the last {self.YEARS} years links {self.title!r}")


@dataclass(frozen=True)
class GovUk:
    """The newest year's file on a GOV.UK statistics page, which is a new page each year with
    the year in its address. GOV.UK's content API lists the page's files by title; `page` and
    `title` hold {year}. Years are tried from this one back. One file of that title, on GOV.UK's
    own file host, or nothing is fetched."""

    page: str
    title: str
    host: str = GOV_UK_FILES
    YEARS = 4

    def address(self) -> tuple[str, str]:
        for year in range(timezone.now().year, timezone.now().year - self.YEARS, -1):
            api = f"https://{GOV_UK}/api/content{self.page.format(year=year)}"
            try:
                content, _ = download(api, GOV_UK)
            except OSError as error:
                if getattr(error, "code", 0) != 404:
                    raise
                continue
            return attachment(content, self.title.format(year=year)), ""
        raise ValueError(f"No page of the last {self.YEARS} years: {self.page}")


def attachment(content: bytes, title: str, starts: bool = False) -> str:
    """The address of the one file on a GOV.UK page (its content API's answer) titled `title`,
    or whose title begins so. It must be on GOV.UK's own file host."""
    wanted = plain_words(title)
    files = json.loads(content).get("details", {}).get("attachments", [])
    found = set()
    for item in files:
        name = plain_words(str(item.get("title", "")))
        if name == wanted or (starts and name.startswith(wanted)):
            found.add(item.get("url", ""))
    if len(found) != 1:
        raise ValueError(f"{len(found)} files on the page are titled {wanted!r}")
    url = found.pop()
    if urlsplit(url).hostname != GOV_UK_FILES:
        raise ValueError(f"The file is on another site: {url[:80]}")
    return url


@dataclass(frozen=True)
class GovUkFile:
    """A file on one GOV.UK page, by how its title begins."""

    page: str
    title: str
    host: str = GOV_UK_FILES

    def address(self) -> tuple[str, str]:
        content, _ = download(f"https://{GOV_UK}/api/content{self.page}", GOV_UK)
        return attachment(content, self.title, starts=True), ""


@dataclass(frozen=True)
class GovUkLatest:
    """A file on the page a GOV.UK collection lists as its latest release, by how its title
    begins: for pages renamed each year in ways that can't be foreseen ("2022 to 2025")."""

    collection: str
    title: str
    host: str = GOV_UK_FILES

    def address(self) -> tuple[str, str]:
        content, _ = download(f"https://{GOV_UK}/api/content{self.collection}", GOV_UK)
        data = json.loads(content)
        paths = {d.get("content_id"): d.get("base_path", "")
                 for d in data.get("links", {}).get("documents", [])}  # fmt: skip
        latest = [
            group.get("documents", [])
            for group in data.get("details", {}).get("collection_groups", [])
            if plain_words(str(group.get("title", ""))) == "latest release"
        ]
        if len(latest) != 1 or len(latest[0]) != 1 or not paths.get(latest[0][0]):
            raise ValueError("The collection doesn't list one latest release")
        return GovUkFile(paths[latest[0][0]], self.title).address()


@dataclass(frozen=True)
class EachYear:
    """A file a year, each on its own year's page (`page` with {year}, from `first`), linked under
    a title that begins `title`. Each year is saved as its own file, `<key>_<year>`. `earlier`
    gives (year, page, title) for years published elsewhere or under other titles. A year with
    no page or no link yet is passed over; a title linked twice, and nothing is fetched."""

    host: str
    page: str
    title: str
    first: int
    earlier: tuple = ()
    # Split years: {year} in the page and title is "2024-25", saved as <key>_2024.
    split: bool = False

    def addresses(self) -> dict[str, str]:
        def label(year: int) -> str:
            return f"{year}-{(year + 1) % 100:02d}" if self.split else str(year)

        years = list(self.earlier) + [
            (year, self.page.format(year=label(year)), self.title.format(year=label(year)))
            for year in range(self.first, timezone.now().year + 1)
        ]
        found = {}
        for year, page, title in years:
            try:
                found[str(year)], _ = Linked(self.host, page, title, starts=True).address()
            except ValueError as error:
                if not str(error).startswith("0 links"):
                    raise
            except OSError as error:
                if getattr(error, "code", 0) != 404:
                    raise
        if not found:
            raise ValueError(f"No year's page links {self.title!r}")
        return found


@dataclass(frozen=True)
class Downloads:
    """Every year's file on one page of download items, each labelled with its year ("Stirling
    Council Climate Change Report 2024-25"), saved as `<key>_<year>` by the year it starts.
    Spreadsheets only; a year labelled twice, and nothing is fetched."""

    host: str
    page: str

    def addresses(self) -> dict[str, str]:
        page = f"https://{self.host}{self.page}"
        content, _ = download(page, self.host)
        text = content.decode("utf-8", "replace")
        found: dict[str, set] = {}
        items = re.findall(
            r'download__item-details-label">(.*?)</div>.*?<a href=[\'"]([^\'"]+)[\'"]', text, re.S
        )
        for label, href in items:
            label = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", label)).split())
            match = re.search(r"((?:19|20)\d\d)\s*[-/]\s*(\d\d)$", label)
            url = urljoin(page, html.unescape(href))
            if not match or not SPREADSHEET.search(urlsplit(url).path):
                continue
            if f"{(int(match[1]) + 1) % 100:02d}" != match[2]:
                raise ValueError(f"{label[-40:]!r} isn't a year and the next")
            found.setdefault(match[1], set()).add(url)
        if not found:
            raise ValueError(f"No year's file is on {self.page}")
        twice = [year for year, urls in found.items() if len(urls) > 1]
        if twice:
            raise ValueError(f"Two files are labelled {twice[0]}")
        for urls in found.values():
            if urlsplit(next(iter(urls))).hostname != self.host:
                raise ValueError("A file is on another site")
        return {year: urls.pop() for year, urls in found.items()}


MONTH_NAMES = ("january", "february", "march", "april", "may", "june", "july", "august",
               "september", "october", "november", "december")  # fmt: skip


@dataclass(frozen=True)
class Quarterly:
    """A file a quarter, each on its own release page that a collection page links. The page's
    link title begins `page` and then says the quarter: "update to 30 June 2025" (the quarter
    ending then), "annual update 2023-24" (to the March that ends it), "1 April 2025 to 31
    March 2026" (to its last month) or "for 2nd Quarter 2026" (a calendar quarter); `months`
    are the months kept. Each release's documents page links one spreadsheet whose title holds
    `file` ("tables", or one of a few). Each is
    saved as `<key>_<YYYYMM>`, the month its quarter ends, from `since`. A quarter given
    twice, a page with two such files or none, and nothing is fetched. Pages of quarters
    already `saved` are opened again only for the newest four, where revisions come."""

    host: str
    collection: str
    page: str
    file: str | tuple
    since: str = ""
    months: tuple = (3, 6, 9, 12)

    def quarter(self, title: str) -> str:
        rest = plain_words(title)[len(plain_words(self.page)) :].strip()
        to = r"\d\d? ([a-z]+) ?((?:19|20)\d\d)"
        if match := re.fullmatch(rf"(?:update to|1 [a-z]+ (?:19|20)\d\d to) {to}", rest):
            month = MONTH_NAMES.index(match[1]) + 1 if match[1] in MONTH_NAMES else 0
            return f"{match[2]}{month:02d}" if month in self.months else ""
        if match := re.fullmatch(r"annual update ((?:19|20)\d\d) (?:(?:19|20)?\d\d)", rest):
            return f"{int(match[1]) + 1}03" if 3 in self.months else ""
        # "for 2nd Quarter 2026": calendar quarters, to the month that ends them.
        if match := re.fullmatch(r"for ([1-4])(?:st|nd|rd|th) quarter ((?:19|20)\d\d)", rest):
            month = int(match[1]) * 3
            return f"{match[2]}{month:02d}" if month in self.months else ""
        return ""

    def addresses(self, saved: frozenset = frozenset()) -> dict[str, str]:
        listing_url = f"https://{self.host}{self.collection}"
        listing, _ = download(listing_url, self.host)
        pages: dict[str, set[str]] = {}
        for href, text in links(listing.decode("utf-8", "replace")):
            title = link_title(text)
            if f" {plain_words(title)} ".startswith(f" {plain_words(self.page)} ") and (
                when := self.quarter(title)
            ):
                if when >= self.since:
                    pages.setdefault(when, set()).add(urljoin(listing_url, href).rstrip("/"))
        if not pages:
            raise ValueError(f"No links on the page are titled {self.page!r} and a quarter")
        if twice := sorted(when for when, urls in pages.items() if len(urls) > 1):
            raise ValueError(f"Two pages give {self.page!r} to {twice[0]}")
        found, recent = {}, sorted(pages)[-4:]
        for when, urls in sorted(pages.items()):
            if when in saved and when not in recent:
                continue
            page = urls.pop() + "/documents/"
            if urlsplit(page).hostname != self.host:
                raise ValueError(f"The page is on another site: {page[:80]}")
            content, _ = download(page, self.host)
            files = {
                urljoin(page, href)
                for href, text in links(content.decode("utf-8", "replace"))
                if SPREADSHEET.search(urlsplit(href).path)
                and any(
                    f" {plain_words(word)} " in f" {plain_words(link_title(text))} "
                    for word in ((self.file,) if isinstance(self.file, str) else self.file)
                )
            }
            if len(files) != 1:
                raise ValueError(
                    f"{len(files)} spreadsheets on the page for {when} hold {self.file!r}"
                )
            url = files.pop()
            if urlsplit(url).hostname != self.host:
                raise ValueError(f"The link leads to another site: {url[:80]}")
            found[when] = url
        return found


SPREADSHEET = re.compile(r"\.(xlsx|xlsm|xls|ods)$", re.I)


@dataclass(frozen=True)
class Monthly:
    """A file a month, each on its own release page that a listing page on `site` links. The
    link's title is one of `page`'s words and the day it's as at: "Datastore as at 30 November
    2026", "As at March 2015" (the day may be left out). Each
    release page links one CSV file, on `host` (the files' own site). Each is saved as
    `<key>_<YYYYMM>`. A month given twice, a page with two CSV files or none, and nothing is
    fetched. Pages of months already `saved` are opened again only for the newest two."""

    site: str
    listing: str
    page: tuple
    host: str

    def month(self, title: str) -> str:
        words = f" {plain_words(title)} "
        start = next((s for s in self.page if words.startswith(f" {plain_words(s)} ")), None)
        if start is None:
            return ""
        rest = plain_words(title)[len(plain_words(start)) :].strip()
        match = re.fullmatch(r"(?:\d\d? )?([a-z]+) ((?:19|20)\d\d)", rest)
        if not match or match[1] not in MONTH_NAMES:
            return ""
        return f"{match[2]}{MONTH_NAMES.index(match[1]) + 1:02d}"

    def addresses(self, saved: frozenset = frozenset()) -> dict[str, str]:
        listing_url = f"https://{self.site}{self.listing}"
        listing, _ = download(listing_url, self.site)
        pages: dict[str, set[str]] = {}
        for href, text in links(listing.decode("utf-8", "replace")):
            if when := self.month(link_title(text)):
                pages.setdefault(when, set()).add(urljoin(listing_url, href).rstrip("/"))
        if not pages:
            raise ValueError(f"No links on the page are titled {self.page!r} and a day")
        if twice := sorted(when for when, urls in pages.items() if len(urls) > 1):
            raise ValueError(f"Two pages give {self.page!r} for {twice[0]}")
        found, recent = {}, sorted(pages)[-2:]
        for when, urls in sorted(pages.items()):
            if when in saved and when not in recent:
                continue
            page = urls.pop()
            if urlsplit(page).hostname != self.site:
                raise ValueError(f"The page is on another site: {page[:80]}")
            content, _ = download(page, self.site)
            files = {urljoin(page, href) for href, _ in links(content.decode("utf-8", "replace"))
                     if urlsplit(href).path.lower().endswith(".csv")}  # fmt: skip
            if len(files) != 1:
                raise ValueError(f"{len(files)} CSV files on the page for {when}")
            url = files.pop()
            if urlsplit(url).hostname != self.host:
                raise ValueError(f"The link leads to another site: {url[:80]}")
            found[when] = url
        return found


@dataclass(frozen=True)
class Found:
    """One year of a `Yearly` file, at the address its page gave just now."""

    host: str
    url: str

    def address(self) -> tuple[str, str]:
        return self.url, ""


LINK = re.compile(r"<a\b[^>]*\bhref=\"([^\"]+)\"[^>]*>(.*?)</a>", re.S | re.I)
FILE_WORDS = re.compile(r"\s(?:XLSX|XLS|CSV|ODS|PDF)\s|\sFirst published", re.I)


def links(page: str) -> list[tuple[str, str]]:
    return [(html.unescape(href), text) for href, text in LINK.findall(page)]


def link_title(text: str) -> str:
    """A link's title: its words, before the file type, size and dates some sites add."""
    words = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text)).split())
    words = words.replace("\u200b", "").strip()
    return FILE_WORDS.split(f" {words} ")[0].strip()


def plain_words(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.casefold()).split())


def title_words(text: str) -> str:
    """A link's title to compare by: plain words, and a range of years written with a dash or
    "to" alike ("2019-20 - 2024-25", "2019-20 to 2024-25": the regulator changed one to the
    other in December 2026)."""
    return re.sub(r"(?<=\d) to (?=\d)", " ", plain_words(text))


@dataclass(frozen=True)
class PublicFile:
    key: str
    source: str
    title: str
    find: (
        Ckan
        | Fixed
        | Linked
        | Yearly
        | EachYear
        | Quarterly
        | Found
        | Nomis
        | Newest
        | GovUk
        | GovUkFile
        | GovUkLatest
        | Collected
    )


STATISTICS = "/landlord-performance/statistical-information/"
ASHE = "/publications/annual-survey-of-hours-and-earnings-{year}/documents/"
ASHE_TITLE = "Annual Survey of Hours and Earnings {year} Supporting Tables"
EMISSIONS = (
    "/government/statistics/uk-local-authority-and-regional-greenhouse-gas-emissions-statistics-"
    "2005-to-{year}"
)
# Ofcom's Connected Nations: each year's data on its own page; 2022 to 2024 on older pages.
SPEEDS = "/phones-and-broadband/coverage-and-speeds"
CONNECTED = SPEEDS + "/connected-nations-{year}/data-downloads-{year}"
OLD_DATA = SPEEDS + "/data"
DATA_2023 = SPEEDS + "/connected-nations-2023/data-downloads"
DATA_2024 = CONNECTED.format(year=2024)
COUNCIL_DATA = "local and unitary authority data ZIP"
SOCIAL_WORK = "/publications/childrens-social-work-statistics-{part}/documents/"
SCHOOLS = "/collections/school-education-statistics/"
SHS = "/publications/{part}/documents/"
SSN = "sustainablescotlandnetwork.org"
CI_FILES = "ci-web-media-production-bucket.s3.eu-west-2.amazonaws.com"  # the Datastore's files
# Each council's page of climate change duties reports: (page, council).
CLIMATE_REPORTS = {
    slug.removeprefix("the-").removeprefix("city-of-").removesuffix("-council").replace("-", "_"): (
        slug,
        name,
    )
    for slug, name in (
        ("aberdeen-city-council", "Aberdeen City"),
        ("aberdeenshire-council", "Aberdeenshire"),
        ("angus-council", "Angus"),
        ("argyll-and-bute-council", "Argyll & Bute"),
        ("clackmannanshire-council", "Clackmannanshire"),
        ("city-of-edinburgh-council", "Edinburgh City"),
        ("comhairle-nan-eilean-siar", "Eilean Siar"),
        ("dumfries-and-galloway-council", "Dumfries & Galloway"),
        ("dundee-city-council", "Dundee City"),
        ("east-ayrshire-council", "East Ayrshire"),
        ("east-dunbartonshire-council", "East Dunbartonshire"),
        ("east-lothian-council", "East Lothian"),
        ("east-renfrewshire-council", "East Renfrewshire"),
        ("falkirk-council", "Falkirk"),
        ("fife-council", "Fife"),
        ("glasgow-city-council", "Glasgow City"),
        ("the-highland-council", "Highland"),
        ("inverclyde-council", "Inverclyde"),
        ("midlothian-council", "Midlothian"),
        ("moray-council", "Moray"),
        ("north-ayrshire-council", "North Ayrshire"),
        ("north-lanarkshire-council", "North Lanarkshire"),
        ("orkney-islands-council", "Orkney Islands"),
        ("perth-and-kinross-council", "Perth & Kinross"),
        ("renfrewshire-council", "Renfrewshire"),
        ("scottish-borders-council", "Scottish Borders"),
        ("shetland-islands-council", "Shetland Islands"),
        ("south-ayrshire-council", "South Ayrshire"),
        ("south-lanarkshire-council", "South Lanarkshire"),
        ("stirling-council", "Stirling"),
        ("west-dunbartonshire-council", "West Dunbartonshire"),
        ("west-lothian-council", "West Lothian"),
    )
}
SOCIAL_SECURITY = "/collections/sg-social-security-scotland-stats-publications/"
SCHOOL_PAGE = "/publications/school-{part}-statistics/documents/"
SOCIAL_WORK_TITLE = "Children's Social Work Statistics {year} - {part} - {tables} Tables"
CARE = "/publications/free-personal-and-nursing-care-scotland-{year}/documents/"
CARE_TITLE = "FPNC, Scotland, {year} data tables - Age "
SDS = "www.skillsdevelopmentscotland.co.uk"
PARTICIPATION = "/publications-statistics/statistics/annual-participation-measure"
LOW_INCOME = "/government/{kind}/children-in-low-income-families-local-area-statistics"
LOW_INCOME_TITLE = (
    "Children in Low Income Families: local area statistics, United Kingdom, financial years ending"
)
EMISSIONS_TITLE = "2005 to {year} UK local and regional greenhouse gas emissions data tables Excel"
# Scotland's 32 councils (S12 codes), every sex, the counts as people.
CLAIMANTS = (
    "geography=2092957701TYPE432&gender=0,1,2&measures=20100&select=date,date_name,"
    "geography_code,geography_name,gender_name,age_name,measure_name,obs_value,obs_status_name"
)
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
    PublicFile("phs_integration", "phs", "Core suite of integration indicators",
               Linked(PHS_SITE, "/publications/core-suite-of-integration-indicators/",
                      "Core suite integration indicators", starts=True)),
    PublicFile("shr_charter", "shr", "Charter returns, every landlord and year",
               Fixed(SHR, "/csv/charter_all_years.csv")),
    PublicFile("shr_corrections", "shr", "Charter corrections, latest year",
               Linked(SHR_SITE, STATISTICS, "Charter Data Correction Log")),
    PublicFile("shr_corrections_2019", "shr", "Charter corrections, 2019-20 to 2024-25",
               Linked(SHR_SITE, STATISTICS, "Charter Data Correction Log 2019-20 to 2024-25")),
    PublicFile("shr_corrections_2013", "shr", "Charter corrections, 2013-14 to 2018-19",
               Linked(SHR_SITE, STATISTICS, "Charter Data Correction Log 2013-14 to 2018-19")),
    PublicFile("shr_stock", "shr", "Homes of every landlord, by council area",
               Linked(SHR_SITE, STATISTICS, "Stock Data All Social Landlords Complete Dataset",
                      starts=True)),
    PublicFile("sepa_waste", "sepa", "Household waste, councils' tables",
               Yearly(SEPA, "/data/waste-data-reporting/household-waste-official-statistics/",
                      "Household Waste data tables")),
    PublicFile("sepa_materials", "sepa", "Household waste by material, councils, to 2021",
               Fixed("data.gov.scot", WASTE_DATA, "household-waste.csv")),
    PublicFile("nrs_population", "nrs", "Mid-year population estimates, every year since 1981",
               Linked(NRS, "/publications/population-estimates-time-series-data/",
                      "Mid Year Population Estimates Time Series Data")),
    PublicFile("nomis_claimants", "nomis", "Claimant count, councils, main age bands",
               Nomis("NM_162_1", CLAIMANTS + "&measure=1&age=0,1,2,3,4", "claimants.csv")),
    PublicFile("nomis_claimants_younger", "nomis", "Claimant count, councils, ages 16 to 39",
               Nomis("NM_162_1", CLAIMANTS + "&measure=1&age=10,11,30,12,13,14",
                     "claimants-younger.csv")),
    PublicFile("nomis_claimants_older", "nomis", "Claimant count, councils, ages 40 and over",
               Nomis("NM_162_1", CLAIMANTS + "&measure=1&age=15,16,17,18,19,20",
                     "claimants-older.csv")),
    PublicFile("nomis_claimant_rates", "nomis", "Claimant rates, councils",
               Nomis("NM_162_1", CLAIMANTS + "&measure=2,3&age=0", "claimant-rates.csv")),
    PublicFile("ashe_tables", "ashe", "Earnings survey's Scottish tables, newest year",
               Newest(GOV_SCOT, ASHE, ASHE_TITLE)),
    PublicFile("desnz_emissions", "desnz", "Local greenhouse gas emissions, newest release",
               GovUk(EMISSIONS, EMISSIONS_TITLE)),
    PublicFile("dwp_children", "dwp", "Children in low income families, newest release",
               GovUkLatest(LOW_INCOME.format(kind="collections"), LOW_INCOME_TITLE)),
    PublicFile("dwp_children_2015_2024", "dwp", "Children in low income families, 2015 to 2024",
               GovUkFile(LOW_INCOME.format(kind="statistics") + "-2014-to-2024", LOW_INCOME_TITLE)),
    PublicFile("sch_leavers", "sch", "School leavers' attainment and destinations",
               Collected(GOV_SCOT, SCHOOLS,
                         "Summary Statistics for Attainment and Initial Leaver Destinations",
                         "{year} edition", "SSAILD", "supplementary tables")),
    PublicFile("sch_curriculum", "sch", "Curriculum for Excellence levels",
               Collected(GOV_SCOT, SCHOOLS, "Achievement of Curriculum for Excellence", "{year}",
                         "ACEL", "Supplementary Tables", split=True)),
    PublicFile("sch_attendance", "sch", "Attendance and absence",
               Yearly(GOV_SCOT, SCHOOL_PAGE.format(part="attendance-and-absence"),
                      "Attendance and absence", split=True, since=2022, after=True)),
    PublicFile("sch_exclusions", "sch", "School exclusions",
               Yearly(GOV_SCOT, SCHOOL_PAGE.format(part="exclusion"), "School exclusions",
                      split=True, since=2022, after=True)),
    PublicFile("sch_looked_after", "sch", "Education outcomes for looked after children",
               EachYear(GOV_SCOT, "/publications/education-outcomes-for-looked-after-children-"
                        "{year}/documents/",
                        "Education Outcomes for Looked After Children Statistics - {year} - Tables",
                        2023, split=True)),
    PublicFile("csw_looked_after", "csw", "Looked after children, additional tables",
               EachYear(GOV_SCOT, SOCIAL_WORK.format(part="looked-after-children-{year}"),
                        SOCIAL_WORK_TITLE.format(year="{year}", part="Looked After Children",
                                                 tables="Additional"),
                        2023, split=True, earlier=(
                   (2022, SOCIAL_WORK.format(part="2022-23-looked-after-children"),
                    "Children's Social Work Statistics - Looked After Children 2022-23 - "
                    "Additional Tables"),))),
    PublicFile("csw_protection", "csw", "Child protection, additional tables",
               EachYear(GOV_SCOT, SOCIAL_WORK.format(part="child-protection-{year}"),
                        SOCIAL_WORK_TITLE.format(year="{year}", part="Child Protection",
                                                 tables="Additional"),
                        2024, split=True, earlier=(
                   (2022, SOCIAL_WORK.format(part="2022-23-child-protection"),
                    "Children's Social Work Statistics - Child Protection 2022-23 - "
                    "Additional Tables"),
                   (2023, SOCIAL_WORK.format(part="child-protection-2023-24"),
                    "Child Protection Statistics 2023-24 - Additional Tables")))),
    PublicFile("csw_protection_main", "csw", "Child protection, publication tables",
               EachYear(GOV_SCOT, SOCIAL_WORK.format(part="child-protection-{year}"),
                        SOCIAL_WORK_TITLE.format(year="{year}", part="Child Protection",
                                                 tables="Publication"),
                        2024, split=True, earlier=(
                   (2022, SOCIAL_WORK.format(part="2022-23-child-protection"),
                    "Children's Social Work Statistics - Child Protection 2022-23 - "
                    "Publication Tables"),
                   (2023, SOCIAL_WORK.format(part="child-protection-2023-24"),
                    "Child Protection Statistics 2023-24 - Publication Tables")))),
    PublicFile("fpnc_65", "fpnc", "Free personal and nursing care, aged 65 and over",
               Newest(GOV_SCOT, CARE, CARE_TITLE + "65+", split=True)),
    PublicFile("fpnc_18_64", "fpnc", "Free personal and nursing care, aged 18 to 64",
               Newest(GOV_SCOT, CARE, CARE_TITLE + "18-64", split=True)),
    PublicFile("sds_participation", "sds", "Annual Participation Measure, supplementary tables",
               Linked(SDS, PARTICIPATION,
                      "Annual Participation Measure {year} Supplementary Tables",
                      starts=True, years=2)),
    PublicFile("ofcom_coverage", "ofcom", "Broadband coverage by council",
               EachYear(OFCOM, CONNECTED, "Fixed broadband coverage and full fibre take-up", 2025,
                        ((2022, OLD_DATA, f"Fixed coverage {COUNCIL_DATA}"),
                         (2023, DATA_2023, f"Fixed coverage {COUNCIL_DATA}"),
                         (2024, DATA_2024, "Fixed coverage: UK nations")))),
    PublicFile("ofcom_performance", "ofcom", "Broadband performance by council",
               EachYear(OFCOM, CONNECTED, "Fixed broadband performance", 2025,
                        ((2022, OLD_DATA, f"Fixed performance {COUNCIL_DATA}"),
                         (2023, DATA_2023, f"Fixed performance {COUNCIL_DATA}"),
                         (2024, DATA_2024, "Fixed performance ZIP")))),
    PublicFile("ofcom_mobile", "ofcom", "Mobile coverage by council",
               EachYear(OFCOM, CONNECTED, "Mobile coverage", 2025,
                        ((2022, OLD_DATA, f"Mobile coverage {COUNCIL_DATA}"),
                         (2023, DATA_2023, f"Mobile coverage {COUNCIL_DATA}"),
                         (2024, DATA_2024, "Mobile coverage UK nations")))),
    PublicFile("ofcom_mobile_5g_2023", "ofcom", "Mobile coverage by council with 5G, 2023",
               Linked(OFCOM, DATA_2023,
                      "Mobile coverage local and unitary authority data with 5g", starts=True)),
    PublicFile("pas", "pas", "Planning Application Statistics, annual tables",
               Collected(GOV_SCOT, "/collections/planning-statistics/", "Planning",
                         ("{year} Annual", "{long} Annual"), "Planning", "Annual Tables",
                         split=True)),
    PublicFile("ctx_collection", "ctx", "Council Tax Collection Statistics, publication tables",
               Collected(GOV_SCOT, "/collections/local-government-finance-statistics/",
                         "Council Tax Collection Statistics", "{year}",
                         "Council Tax Collection Statistics", "Publication tables", split=True)),
    PublicFile("shs_culture", "shs", "Household survey: satisfaction with cultural services",
               EachYear(GOV_SCOT, SHS.format(part="cultural-engagement-in-scotland-{year}"),
                        "Cultural engagement in Scotland {year} Excel Tables", 2025,
                        earlier=((2024, SHS.format(part="satisfaction-with-local-authority-"
                                                        "cultural-services-in-scotland-2024"),
                                  "Scottish Household Survey SHS 2024 Satisfaction With Local "
                                  "Authority Cultural Services"),))),
    PublicFile("shs_health", "shs", "Household survey: local health services",
               EachYear(GOV_SCOT, SHS.format(part="scottish-household-survey-{year}-local-health-"
                                                  "services-and-local-authority-sport-and-leisure-"
                                                  "facilities"),
                        "Scottish Household Survey SHS {year} Local Health Services publication "
                        "tables", 2024)),
    PublicFile("shs_leisure", "shs", "Household survey: sport and leisure facilities",
               EachYear(GOV_SCOT, SHS.format(part="scottish-household-survey-{year}-local-health-"
                                                  "services-and-local-authority-sport-and-leisure-"
                                                  "facilities"),
                        "Scottish Household Survey SHS {year} Satisfaction with Local Leisure "
                        "Facilities", 2024)),
    PublicFile("shs_councils", "shs", "Household survey: perceptions of local councils",
               EachYear(GOV_SCOT, SHS.format(part="scottish-household-survey-perceptions-of-local-"
                                                  "councils-{year}"),
                        "Scottish Household Survey Perceptions of Local Councils {year} Tables",
                        2023)),
    PublicFile("shs_schools", "shs", "Household survey: satisfaction with schools",
               EachYear(GOV_SCOT, SHS.format(part="scottish-household-survey-satisfaction-with-"
                                                  "schools-{year}"),
                        "Scottish Household Survey Satisfaction with Schools {year} Tables",
                        2023)),
    *(PublicFile(f"ccr_{key}", "ccr", f"Climate change duties report: {name}",
                 Downloads(SSN, f"/organisation-report/{slug}/"))
      for key, (slug, name) in CLIMATE_REPORTS.items()),
    # Holds personal details: saved only through removal.py, never shared (docs/datasets/03).
    PublicFile("ci_datastore", "ci", "Care Inspectorate Datastore: every registered care service",
               Monthly("www.careinspectorate.scot", "/resources-data/data-and-statistics/datastore",
                       ("Datastore as at", "As at"), CI_FILES)),
    PublicFile("swf", "swf", "Scottish Welfare Fund statistics",
               Quarterly(GOV_SCOT, SOCIAL_SECURITY, "Scottish Welfare Fund statistics", "tables",
                         since="201803")),
    PublicFile("dhp", "swf", "Discretionary Housing Payments in Scotland",
               Quarterly(GOV_SCOT, SOCIAL_SECURITY, "Discretionary Housing Payments in Scotland",
                         ("tables", "data"), since="201803", months=(3,))),
    # Homelessness: the full time series, and each year's own tables for its breakdowns, whose
    # table numbers change from year to year (the pack finds them by their headings).
    PublicFile("hl_series", "hl", "Homelessness in Scotland: full statistical time series",
               Linked(GOV_SCOT,
                      "/publications/homelessness-in-scotland-full-statistical-time-series/documents/",
                      "Homelessness in Scotland: Main tables - full statistical time series up to "
                      "{year}", years=2, split=True)),
    PublicFile("hl_tables", "hl", "Homelessness in Scotland: main tables",
               EachYear(GOV_SCOT, "/publications/homelessness-in-scotland-{year}/documents/",
                        "Main tables", 2022, split=True)),
    # Each release repeats every quarter since 2019.
    PublicFile("pse", "pse", "Public sector employment: employment by organisation",
               Quarterly(GOV_SCOT, "/collections/public-sector-employment-by-organisation-"
                                   "statistics/",
                         "Public sector employment in Scotland: employment by organisation",
                         "employment by organisation", since="202603")),
    PublicFile("ndr", "ndr", "Non-domestic rates income statistics",
               Linked(GOV_SCOT, "/publications/non-domestic-rates-income-statistics/documents/",
                      "Non-domestic rates income: excel table")),
)  # fmt: skip
SOURCES = {
    "phs": "Public Health Scotland", "shr": "Scottish Housing Regulator",
    "sepa": "Scottish Environment Protection Agency", "nrs": "National Records of Scotland",
    "nomis": "Nomis (ONS claimant count)", "ashe": "Annual Survey of Hours and Earnings",
    "desnz": "Department for Energy Security and Net Zero", "ofcom": "Ofcom Connected Nations",
    "dwp": "Department for Work and Pensions",
    "sds": "Skills Development Scotland",
    "csw": "Children's social work statistics (Scottish Government)",
    "sch": "School statistics (Scottish Government)",
    "fpnc": "Free personal and nursing care (Scottish Government)",
    "swf": "Scottish Welfare Fund and Discretionary Housing Payments (Scottish Government)",
    "pas": "Planning Application Statistics (Scottish Government)",
    "ctx": "Council Tax Collection Statistics (Scottish Government)",
    "shs": "Scottish Household Survey (Scottish Government)",
    "ccr": "Councils' climate change duties reports (Sustainable Scotland Network)",
    "ci": "Care Inspectorate Datastore",
    "hl": "Homelessness in Scotland (Scottish Government)",
    "pse": "Public Sector Employment by organisation (Scottish Government)",
    "ndr": "Non-domestic rates income statistics (Scottish Government)",
}  # fmt: skip


def files_of(source: str) -> list[PublicFile]:
    return [item for item in FILES if item.source == source]


def years_of(item: PublicFile) -> list[PublicFile]:
    """A `Yearly` file as one file a year, as its page links them now. Others as they are."""
    if not isinstance(item.find, Yearly | EachYear | Quarterly | Downloads | Monthly):
        return [item]
    if isinstance(item.find, Quarterly | Monthly):
        saved = frozenset(key[len(item.key) + 1 :] for key in saved_keys(item))
        found = item.find.addresses(saved)
    else:
        found = item.find.addresses()
    return [
        PublicFile(f"{item.key}_{year}", item.source, f"{item.title}, {year}",
                   Found(item.find.host, url))
        for year, url in found.items()
    ]  # fmt: skip


def saved_keys(item: PublicFile) -> list[str]:
    """The keys a file is saved under: a `Yearly` file's years, newest first."""
    if not isinstance(item.find, Yearly | EachYear | Quarterly | Downloads | Monthly):
        return [item.key]
    keys = Snapshot.objects.filter(source__regex=rf"^{item.key}_\d{{4}}(\d\d)?$").values_list(
        "source", flat=True
    )
    return sorted(set(keys), reverse=True)


def name_of(url: str) -> str:
    return unquote(PurePosixPath(urlsplit(url).path).name)


def save(item: PublicFile, now: datetime) -> bool:
    """Save the file if it's new or has changed. Raises if it can't be fetched or is damaged."""
    url, _ = item.find.address()
    name = getattr(item.find, "name", "") or name_of(url)
    if not FILE.search(name):
        raise ValueError(f"The address doesn't name a known type of file: {name[:60]}")
    latest = Snapshot.objects.filter(source=item.key).first()
    since = latest.source_modified if latest and latest.url == url else ""
    if isinstance(item.find, Nomis):
        content, modified = item.find.fetch(since)
    else:
        content, modified = download(url, item.find.host, since)  # never another host
    if content is None:
        return False
    if latest and latest.sha256 == hashlib.sha256(content).hexdigest():
        return False
    stored = None
    if removal.holds_details(item.key):  # before it's saved, so removed details never return
        stored, _ = removal.blank(content, removal.removal_list())
    with transaction.atomic():
        snapshot = save_version(
            item.key, content, name, url=url, modified=modified, now=now, stored=stored
        )
        Check.objects.create(
            source=item.key, checked_at=now, outcome=Check.Outcome.SAVED, snapshot=snapshot
        )
    return True


def ingest(source: str) -> Check:
    """Save every new or changed file of one source, with one check for the whole run."""
    now, problems, saved = timezone.now(), [], 0
    for listed in files_of(source):
        try:
            items = years_of(listed)
        except Exception as error:
            logger.exception("%s: couldn't list %s", source, listed.key)
            problems.append(f"{listed.title}: {type(error).__name__}: {str(error)[:200]}")
            continue
        for item in items:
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
