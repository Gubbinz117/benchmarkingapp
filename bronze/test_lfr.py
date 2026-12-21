"""The LFR finder, with gov.scot replaced by a small copy that behaves the same."""

import gzip
import io
import zipfile
from datetime import time, timedelta
from unittest.mock import patch
from urllib.parse import quote

from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from accounts.testing import SignedIn

from . import lfr
from .models import Check, Row, Snapshot
from .storage import compact


def zipped(text: str) -> bytes:
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr("sheet.xml", text)
    return file.getvalue()


def address(year: str, name: str) -> str:
    folder = "/binaries/documents/slgfs" if year else "/binaries/documents/form"
    return f"{folder}/{year}/govscot%3Adocument/{quote(name.replace(' ', '+'), safe='')}"


class Site:
    """Files by year ("" for the blank return), served as gov.scot does."""

    def __init__(self):
        self.files = {
            "2023-24": {"2023-24 LFR 05 - Roads & Transport - revised on 3 February 2026.xlsx"},
            "2024-25": {
                "2024-25 LFR 01 - Education - revised on 30 June 2026.xlsx",
                "2024-25 LFR 01 - ELC -  Early Learning and Childcare.xlsx",
                "LFR 2024-25 - Guidance v2.pdf",
            },
            "": {"LFR 2025-26 - Blank Return - Protected.xlsx"},
        }
        self.content, self.dates, self.failing, self.asked = {}, {}, set(), []

    def download(self, url, host, since=""):
        assert host == lfr.HOST and url.startswith(f"https://{host}/")
        path = url.removeprefix(f"https://{host}")
        self.asked.append(path)
        if any(part in path for part in self.failing):
            raise OSError("offline")
        if path.startswith("/collections/"):
            links = [
                f"/publications/scottish-local-government-finance-statistics-slgfs-{y}-workbooks/"
                for y in self.files
                if y
            ]
            links += ["/publications/something-else/", "/x-2016-17-workbooks/"]
            return "".join(f'<a href="{link}">Page</a>' for link in links).encode(), ""
        if path.endswith("/documents/"):
            year = next((y for y in self.files if y and y in path), "")
            # Each file is linked twice: from its cover, without words, and its title.
            return "".join(
                f'<a href="{address(year, n)}"></a><a href="{address(year, n)}">{n[:-5]}</a>'
                for n in sorted(self.files[year])
            ).encode(), ""
        date = self.dates.get(path, "Tue, 03 Feb 2026 09:30:00 GMT")
        if since == date:
            return None, since
        default = b"%PDF-1.7\n%%EOF" if path.endswith(".pdf") else zipped(path)
        return self.content.get(path, default), date

    def ingest(self) -> Check:
        with patch.object(lfr, "download", self.download), patch.object(lfr, "logger"):
            return lfr.ingest()


class NamesTests(SimpleTestCase):
    def test_every_way_the_returns_have_been_named(self):
        for name, code in (
            ("SLGFS 2017-18 - Source Workbooks - LFR 00 - Final.xlsx", "00"),
            ("SLGFS 2017-18 - Source Workbooks - CRFinal - Final.xlsx", "cr"),
            ("2018-19 CR Final - revised 20 April 2021.xlsx", "cr"),
            ("LFR 2017-18 - Workbook - LFR 05 - Publish standard - Revised 09.03.2021.xlsx", "05"),
            ("2019-20 LFR A0 - Accounts - revised on 28 Feb 2023.xlsx", "a0"),
            ("2024-25 LFR 01 - ELC -  Early Learning and Childcare.xlsx", "01elc"),
            ("LFR 2025-26 - Blank Return - Protected.xlsx", "form"),
            ("LFR 2025-26 - Blank Return - LFR 24 - Protected.xlsx", "form24"),
            ("Guidance Notes for Completion of 2019-20 LFRs.pdf", "guidance"),
            ("Notes on producing LFR time series' from 2011-12 to 2021-22.docx", "timeseries"),
            ("2024-25 LFR 99 - Something new.xlsx", "99"),
            ("Correction notice.pdf", ""),
        ):
            self.assertEqual(lfr.which_return(name), code, name)

    def test_a_revision_keeps_an_unknown_files_name(self):
        first = lfr.fallback("2024-25 Extra table - published on 3 February 2026.xlsx")
        self.assertEqual(first, lfr.fallback("2024-25 Extra table - revised on 1 May 2027.xlsx"))

    def test_files_that_look_like_the_same_return_are_both_kept(self):
        page = "".join(f'<a href="/x/LFR 05 - {part}.xlsx">x</a>' for part in ("Roads", "Ferries"))
        keys = [d.key for d in lfr.documents(page, lfr.FORM, "2024-25")]
        self.assertEqual(
            keys, ["lfr_2024-25_other-lfr-05-roads", "lfr_2024-25_other-lfr-05-ferries"]
        )


class IngestTests(TestCase):
    def setUp(self):
        self.site = Site()

    def keys(self):
        return sorted(Snapshot.objects.values_list("source", flat=True))

    def test_finds_every_year_and_saves_the_files_whole(self):
        check = self.site.ingest()
        self.assertEqual((check.outcome, check.detail), ("saved", "5 new or changed files"))
        self.assertEqual(
            self.keys(),
            [
                "lfr_2023-24_05",
                "lfr_2024-25_01",
                "lfr_2024-25_01elc",
                "lfr_2024-25_guidance",
                "lfr_2025-26_form",
            ],
        )
        path = address("2023-24", next(iter(self.site.files["2023-24"])))
        saved = Snapshot.objects.get(source="lfr_2023-24_05")
        self.assertEqual(gzip.decompress(saved.original.content), zipped(path))
        self.assertFalse(Row.objects.exists())
        self.assertEqual(compact(), 0)

    def test_nothing_is_saved_twice_and_a_quiet_day_is_one_check(self):
        self.site.ingest()
        before = Check.objects.count()
        self.assertEqual(self.site.ingest().outcome, "unchanged")
        self.assertEqual((Snapshot.objects.count(), Check.objects.count()), (5, before + 1))

    def test_a_reissue_is_a_new_version_under_a_new_name_or_the_same_one(self):
        self.site.ingest()
        self.site.files["2023-24"] = {"2023-24 LFR 05 - Roads - revised on 1 May 2027.xlsx"}
        path = address("2024-25", "LFR 2024-25 - Guidance v2.pdf")
        self.site.content[path] = b"%PDF-1.7 new\n%%EOF"
        self.site.dates[path] = "Fri, 01 May 2027 09:30:00 GMT"
        self.assertEqual(self.site.ingest().detail, "2 new or changed files")
        for key in ("lfr_2023-24_05", "lfr_2024-25_guidance"):
            self.assertEqual(Snapshot.objects.filter(source=key).count(), 2)

    def test_the_same_file_under_a_new_name_is_not_a_new_version(self):
        self.site.ingest()
        old = address("2023-24", next(iter(self.site.files["2023-24"])))
        name = "2023-24 LFR 05 - Roads.xlsx"
        self.site.files["2023-24"] = {name}
        self.site.content[address("2023-24", name)] = zipped(old)
        self.assertEqual(self.site.ingest().outcome, "unchanged")

    def test_a_new_year_is_found_by_itself(self):
        self.site.ingest()
        self.site.files["2025-26"] = {"2025-26 LFR 03 - Social Work.xlsx"}
        self.site.ingest()
        self.assertIn("lfr_2025-26_03", self.keys())

    def test_damaged_files_and_web_pages_are_refused_and_the_rest_saved(self):
        for content in (b"<html>Sorry</html>", zipped("x" * 500)[:-30], b"PK\x03\x04 cut"):
            with self.subTest(content[:10]):
                site, name = Site(), next(iter(self.site.files["2023-24"]))
                site.content[address("2023-24", name)] = content
                check = site.ingest()
                self.assertEqual(check.outcome, "failed")
                self.assertIn("LFR 05", check.detail)
                self.assertNotIn("lfr_2023-24_05", self.keys())
                self.assertIn("lfr_2024-25_01", self.keys())

    def test_one_page_failing_does_not_stop_the_others(self):
        self.site.failing = {"2024-25-workbooks"}
        check = self.site.ingest()
        self.assertEqual(check.outcome, "failed")
        self.assertIn("the page for 2024-25", check.detail)
        self.assertEqual(self.keys(), ["lfr_2023-24_05", "lfr_2025-26_form"])

    def test_says_when_the_site_is_down_or_a_year_disappears(self):
        self.site.ingest()
        self.site.failing = {"/collections/"}
        self.assertIn("list of years", self.site.ingest().detail)
        self.site.failing = set()
        del self.site.files["2023-24"]
        self.assertIn("No longer listed: 2023-24", self.site.ingest().detail)
        self.assertEqual(Snapshot.objects.count(), 5)

    def test_checked_once_a_day_and_hourly_after_a_failure(self):
        now, at = timezone.now(), time(5)
        self.assertTrue(lfr.due(now, at))
        self.site.ingest()
        self.assertTrue(lfr.due(now + timedelta(days=1, hours=1), at))
        self.site.failing = {"/collections/"}
        failed = self.site.ingest().checked_at
        self.assertFalse(lfr.due(failed + timedelta(minutes=50), at))
        self.assertTrue(lfr.due(failed + timedelta(minutes=61), at))


class PageTests(SignedIn, TestCase):
    def test_data_page_lists_years_and_downloads_the_original(self):
        site = Site()
        site.files["2024-25"].add("Correction notice.pdf")
        site.ingest()
        page = self.client.get("/data/")
        for text in ("2024-25", "Roads and transport", "1 not recognised", "Blank form only"):
            self.assertContains(page, text)
        saved = Snapshot.objects.get(source="lfr_2023-24_05")
        self.assertRedirects(self.client.get(f"/raw/{saved.pk}/"), f"/raw/{saved.pk}/file")
        reply = self.client.get(f"/raw/{saved.pk}/file")
        self.assertIn("2023-24 LFR 05 - Roads & Transport", reply["Content-Disposition"])
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(reply.content)))

    def test_overview_says_when_the_check_failed(self):
        self.assertNotContains(self.client.get("/"), "Council spending returns")
        site = Site()
        site.failing = {"/collections/"}
        site.ingest()
        self.assertContains(self.client.get("/"), "Council spending returns")
