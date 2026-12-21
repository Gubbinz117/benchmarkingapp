import gzip
import io
from datetime import UTC, datetime, time, timedelta
from unittest.mock import patch

import openpyxl
from django.db import DatabaseError, transaction
from django.test import TestCase

from accounts.testing import SignedIn

from . import ingest as ingest_module
from . import storage as storage_module
from .ingest import fetch, ingest, parse
from .models import Check, OriginalFile, Row, Snapshot
from .parse import find_table
from .schedule import is_due
from .sources import HOST, SOURCES
from .storage import compact

SOURCE = SOURCES[0]
V1 = b"\xef\xbb\xbfCode,LGBF Year,Value\r\nC&L01,2010-11, 1.50 \r\n,,\r\n"


def run(content, source=SOURCE):
    """Ingest one source with Spatial Hub replaced by `content` (or an error)."""
    resources = {source.resource_id: {"url": f"https://{HOST}/f.csv", "last_modified": "then"}}
    behaviour = (
        {"side_effect": content} if isinstance(content, Exception) else {"return_value": content}
    )
    with (
        patch.object(ingest_module, "fetch_resources", return_value=resources),
        patch.object(ingest_module, "fetch", **behaviour),
        patch.object(ingest_module, "logger"),
    ):
        return ingest([source])[0]


class IngestTests(TestCase):
    def test_saves_rows_and_file_exactly_as_published(self):
        check = run(V1)
        self.assertEqual(check.outcome, Check.Outcome.SAVED)
        self.assertEqual(check.snapshot.columns, ["Code", "LGBF Year", "Value"])
        rows = check.snapshot.rows.all()
        self.assertEqual([r.values for r in rows], [["C&L01", "2010-11", " 1.50 "], ["", "", ""]])
        self.assertEqual({r.ingested_at for r in rows}, {check.checked_at})
        self.assertEqual(gzip.decompress(check.snapshot.original.content), V1)

    def test_unchanged_file_is_logged_but_not_saved_again(self):
        run(V1)
        self.assertEqual(run(V1).outcome, Check.Outcome.UNCHANGED)
        self.assertEqual((Snapshot.objects.count(), Row.objects.count()), (1, 2))
        self.assertEqual(Check.objects.count(), 2)

    def test_any_change_saves_every_row_again(self):
        run(V1)
        run(V1.replace(b"1.50", b"1.51"))
        self.assertEqual((Snapshot.objects.count(), Row.objects.count()), (2, 4))

    def test_going_back_to_an_earlier_version_is_a_change(self):
        for content in (V1, V1.replace(b"1.50", b"1.51"), V1):
            self.assertEqual(run(content).outcome, Check.Outcome.SAVED)

    def test_changed_columns_are_saved_as_they_are(self):
        run(V1)
        check = run(b"Indicator,New\nC&L01,x\n")
        self.assertEqual(check.snapshot.columns, ["Indicator", "New"])
        self.assertEqual(check.detail, "The columns changed")

    def test_failures_are_recorded_and_save_nothing(self):
        for content in (OSError("offline"), b"<html>Sorry</html>", b"Code,Value\n"):
            self.assertEqual(run(content).outcome, Check.Outcome.FAILED)
        self.assertEqual(Snapshot.objects.count(), 0)

    def test_dataset_lookup_failure_is_recorded_for_every_source(self):
        with (
            patch.object(ingest_module, "fetch_resources", side_effect=OSError("offline")),
            patch.object(ingest_module, "logger"),
        ):
            checks = ingest()
        self.assertEqual([c.outcome for c in checks], [Check.Outcome.FAILED] * len(SOURCES))

    def test_database_refuses_changes(self):
        run(V1)
        for model in (Snapshot, OriginalFile, Row, Check):
            table = model.objects.all()
            for action in (
                lambda t=table: t._raw_delete("default"),
                lambda t=table: t.update(id=9),
            ):
                with (
                    self.assertRaisesMessage(DatabaseError, "append-only"),
                    transaction.atomic(),
                ):
                    action()

    def test_only_spatial_hub_is_contacted(self):
        for url in ("http://data.spatialhub.scot/f.csv", "https://example.com/f.csv"):
            with self.assertRaises(ValueError):
                fetch(url)


class ParseTests(TestCase):
    def test_windows_encoding(self):
        encoding, _, rows = parse("Title\n£000\n".encode("cp1252"), "csv")
        self.assertEqual((encoding, rows), ("cp1252", [["£000"]]))

    def test_spreadsheet(self):
        book = openpyxl.Workbook()
        for row in (["Code", "Old"], ["C&L01", 3.42], ["C&L02", None]):
            book.active.append(row)
        file = io.BytesIO()
        book.save(file)
        _, columns, rows = parse(file.getvalue(), "xlsx")
        self.assertEqual((columns, rows), (["Code", "Old"], [["C&L01", "3.42"], ["C&L02", ""]]))


def workbook(**sheets) -> bytes:
    book = openpyxl.Workbook()
    book.remove(book.active)
    for name, rows in sheets.items():
        sheet = book.create_sheet(name)
        for row in rows:
            sheet.append(row)
    file = io.BytesIO()
    book.save(file)
    return file.getvalue()


class FindTableTests(TestCase):
    """The table is found wherever it is, or the file is refused. Never a guess."""

    HEADER, ROW = ["Code", "LocalAuthority", "Year"], ["C&L01", "Fife", "2010-11"]
    KNOWN = {"code", "localauthority", "year"}

    def find(self, content):
        place = find_table(content, "csv", self.KNOWN)
        return place, parse(content, "csv", place)[1:]

    def test_line_1_of_the_only_sheet_is_the_usual_place(self):
        for header in (b"Code,LocalAuthority,Year", b"A,B,C", b"Code,B,C"):
            self.assertIsNone(find_table(header + b"\nC&L01,Fife,2010-11\n", "csv", self.KNOWN))

    def test_a_header_further_down(self):
        text = "Real terms\n\nMarch\nCode [r],Local Authority,YEAR [Note 2]\nC&L01,Fife,2010-11\n"
        place, (columns, rows) = self.find(text.encode())
        self.assertEqual(place, {"sheet": "", "line": 4})
        self.assertEqual((columns[0], rows), ("Code [r]", [self.ROW]))

    def test_another_sheet_whatever_its_name(self):
        notes = [["Notes"], ["Code", "What the code means"]]
        place, (columns, rows) = self.find(
            workbook(Cover=notes, Whatever=[["Title"], self.HEADER, self.ROW])
        )
        self.assertEqual(place, {"sheet": "Whatever", "line": 2})
        self.assertEqual((columns, rows), (self.HEADER, [self.ROW]))

    def test_unclear_files_are_refused(self):
        for content, reason in (
            (workbook(A=[self.HEADER, self.ROW], B=[self.HEADER, self.ROW]), "More than one sheet"),
            (workbook(A=[["x"]], B=[["y"]]), "which sheet"),
            (b"Published March\nIndicator,Council,Period\nC&L01,Fife,2010-11\n", "which line"),
            (b"\xd0\xcf\x11\xe0 old", "old Excel file"),
            (b"\xef\xbb\xbf\n<html>", "web page"),
        ):
            with self.subTest(reason), self.assertRaisesMessage(ValueError, reason):
                find_table(content, "csv", self.KNOWN)

    def test_where_it_was_is_kept_with_the_version(self):
        first = run(b"Notes\n\n" + V1.removeprefix(b"\xef\xbb\xbf").replace(b"Value", b"Unit"))
        self.assertEqual(first.snapshot.place, {"sheet": "", "line": 3})
        self.assertIn("starts on line 3", first.detail)
        before = list(first.snapshot.cells())
        run(V1)
        self.assertEqual(compact(), 2)
        old = Snapshot.objects.get(pk=first.snapshot.pk)
        self.assertEqual(list(old.cells()), before)


class ScheduleTests(TestCase):
    def test_due(self):
        now = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
        ok, failed = Check.Outcome.UNCHANGED, Check.Outcome.FAILED
        for hours_ago, outcome, expected in (
            (1, ok, False),  # after 06:00 today
            (7, ok, True),  # before 06:00 today
            (0.5, failed, False),
            (1, failed, True),
        ):
            last = Check(checked_at=now - timedelta(hours=hours_ago), outcome=outcome)
            self.assertIs(is_due(last, now, time(6)), expected, (hours_ago, outcome))
        self.assertTrue(is_due(None, now, time(6)))


class SnapshotPageTests(SignedIn, TestCase):
    def test_rows_and_original_file(self):
        pk = run(V1).snapshot.pk
        self.assertContains(self.client.get(f"/raw/{pk}/"), "C&amp;L01")
        self.assertEqual(self.client.get(f"/raw/{pk}/file").content, V1)
        self.assertEqual(self.client.get("/raw/999/").status_code, 404)


class StorageTests(SignedIn, TestCase):
    """Only the latest version keeps its rows; older ones are read from their originals."""

    def test_old_versions_read_the_same_after_their_rows_go(self):
        old = run(V1).snapshot
        new = run(V1.replace(b"1.50", b"1.51")).snapshot
        before = list(old.cells())
        table = lambda: self.client.get(f"/raw/{old.pk}/").content.split(b"<table>")[1][:500]  # noqa: E731
        page = table()
        self.assertEqual(compact(), 2)
        self.assertFalse(old.rows.exists())
        self.assertEqual(list(old.cells()), before)
        self.assertEqual(list(old.cells(1, 2)), before[1:2])
        self.assertEqual(table(), page)
        self.assertEqual(self.client.get(f"/raw/{old.pk}/file").content, V1)
        self.assertEqual(new.rows.count(), 2)
        self.assertEqual(compact(), 0)

    def test_spreadsheets_too(self):
        source = next(source for source in SOURCES if source.format == "xlsx")
        for value in (3.42, 5):
            book, file = openpyxl.Workbook(), io.BytesIO()
            for row in (["Code", "Old", "When"], ["C&L01", value, datetime(2026, 1, 2)]):
                book.active.append(row)
            book.save(file)
            run(file.getvalue(), source)
        old = Snapshot.objects.last()
        self.assertEqual(compact(), 1)
        self.assertEqual(list(old.cells()), [(1, ["C&L01", "3.42", "2026-01-02T00:00:00"])])

    def test_the_database_protects_the_latest_rows_and_every_original(self):
        old, new = run(V1).snapshot, run(V1.replace(b"1.50", b"1.51")).snapshot
        for table in (new.rows.all(), OriginalFile.objects.filter(snapshot=old)):
            with self.assertRaisesMessage(DatabaseError, "append-only"), transaction.atomic():
                table._raw_delete("default")

    def test_rows_stay_if_the_original_reads_differently(self):
        old = run(V1).snapshot
        run(V1.replace(b"1.50", b"1.51"))
        different = iter([(1, ["C&L01", "2010-11", "1.5"])])
        with (
            patch.object(Snapshot, "original_cells", return_value=different),
            patch.object(storage_module, "logger"),
        ):
            self.assertEqual(compact(), 0)
        self.assertEqual(old.rows.count(), 2)
