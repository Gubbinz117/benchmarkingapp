"""Sources read whole by tables: areas, periods, the reader, the packs, builds and checks."""

import json
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from accounts.testing import SignedIn
from bronze import public
from bronze.ingest import download as real_download
from bronze.lfr import save_version
from bronze.models import Snapshot

from . import areas, datasets, packs, rebuilds, tidy
from .models import Acceptance, IndicatorValue, SourceCheck, SourceTable, SourceValue

COUNCILS = json.loads((Path(settings.BASE_DIR) / "packs/lgbf/1.json").read_text())["councils"]
SPEC = {
    "title": "Reviews", "about": "Test.", "files": ["test_file"],
    "area": {"names": ["CA"], "by": "code", "flag": ["CAQF"]},
    "period": {"names": ["FinancialYear"], "kind": "financial"},
    "dims": {"sex": {"title": "Sex", "names": ["Sex"],
                     "values": {"female": ["Female"], "male": ["Male"]}},
             "domain": {"title": "Area", "names": [], "values": {"speech": ["Speech"]}}},
    "measures": {"reviews": {"title": "Reviews", "names": ["NumberOfReviews"]},
                 "no_concerns": {"title": "No concerns", "names": ["NoConcerns"]},
                 "speech.no_concern": {"title": "Speech: no concern", "names": ["SpeechNoConcern"],
                                       "measure": "no_concern", "dims": {"domain": "speech"},
                                       "flag": ["SpeechNoConcernQF"]}},
}  # fmt: skip
CSV = (
    "Notes: a title line above the table\n"
    "CA,CAQF,Sex,FinancialYear,NumberOfReviews,NoConcerns,SpeechNoConcern,SpeechNoConcernQF\n"
    "S12000047,,Female,2013/14,100,80,0,z\n"
    "S12000015,,Male,2014/15,50,40,45,\n"
    ",:,Female,2014/15,3,2,1,\n"
    "RA2704,,Male,2014/15,4,c,2,\n"
)


def pack(**tables) -> dict:
    return {"source": "phs", "number": 1, "made": "2026-12-21", "engine": packs.ENGINE,
            "why": "Test.", "councils": COUNCILS,
            "tables": tables or {"reviews": SPEC}}  # fmt: skip


class AreaTests(SimpleTestCase):
    def test_every_spelling_and_code(self):
        self.assertEqual(areas.find("S12000047", "code")[:2], ("Fife", "council"))
        self.assertEqual(areas.find("S12000015", "code")[0], "Fife")  # its code before 2018
        self.assertEqual(areas.find("City of Edinburgh")[0], "Edinburgh City")
        self.assertEqual(areas.find("Angus (c-n)")[0], "Angus")
        self.assertEqual(areas.find("Orkney Islands (c-n) *")[0], "Orkney Islands")
        self.assertEqual(areas.find("Stirling Council")[0], "Stirling")
        self.assertEqual(areas.find("Na h-Eileanan Siar")[0], "Eilean Siar")
        self.assertEqual(areas.find("S08000029", "code"), ("NHS Fife", "health_board", "S08000029"))
        self.assertEqual(areas.find("S92000003", "code")[:2], ("Scotland", "scotland"))
        self.assertEqual(areas.find("Grant Aided"), ("Grant Aided", "other", ""))
        self.assertEqual(len(areas.councils()), 32)


class PeriodTests(SimpleTestCase):
    def test_periods_stay_as_the_source_gives_them(self):
        self.assertEqual(tidy.period("2013/14", "financial"), "2013-14")
        self.assertEqual(tidy.period("2013-2014", "academic"), "2013-14")
        self.assertEqual(tidy.period("201607", "month"), "2016-07")
        self.assertEqual(tidy.period("2024", "calendar"), "2024")
        self.assertEqual(tidy.period("2024.0", "calendar"), "2024")
        with self.assertRaises(ValueError):
            tidy.period("2013/15", "financial")
        with self.assertRaises(ValueError):
            tidy.period("2024", "financial")

    def test_the_lgbf_year_is_a_separate_rule(self):
        self.assertEqual(tidy.lgbf_year("2016-03", "month", "same"), "2015-16")
        self.assertEqual(tidy.lgbf_year("2016-04", "month", "same"), "2016-17")
        self.assertEqual(tidy.lgbf_year("2024", "calendar", "year_starts"), "2024-25")  # SEPA
        self.assertEqual(tidy.lgbf_year("2025", "calendar", "year_ends"), "2024-25")  # ASHE
        self.assertEqual(tidy.lgbf_year("2024", "calendar", "same"), "")  # never guessed
        self.assertEqual(tidy.lgbf_year("2024-25", "financial", "none"), "")


class ReadTests(SimpleTestCase):
    def read(self, text=CSV, spec=SPEC):
        return tidy.read(text.encode(), "csv", spec, COUNCILS)

    def test_a_wide_file_becomes_tidy_values(self):
        reading = self.read()
        self.assertEqual(reading.place, {"sheet": "", "line": 2})
        found = {(v.area, v.period, v.measure, tuple(v.dims.items())): v for v in reading.values}
        fife = found["Fife", "2013-14", "no_concern", (("sex", "female"), ("domain", "speech"))]
        self.assertIsNone(fife.value)  # z: not assessed, never 0
        self.assertEqual(fife.flag, "z")
        self.assertEqual(fife.year, "2013-14")
        self.assertEqual(found["Fife", "2014-15", "reviews", (("sex", "male"),)].value, 50)
        unknown = found["Not known (:)", "2014-15", "reviews", (("sex", "female"),)]
        self.assertEqual(unknown.area_type, "other")
        hidden = found["RA2704", "2014-15", "no_concerns", (("sex", "male"),)]
        self.assertEqual((hidden.value, hidden.flag), (None, "c"))
        self.assertEqual(reading.unknown_columns, [])

    def test_landlords_and_line_breaks_inside_cells(self):
        spec = {"title": "t", "about": "a", "files": ["f"], "area": {"names": ["Landlord"]},
                "period": {"names": ["Year"], "kind": "financial"},
                "measures": {
                    "arrears": {"title": "Arrears", "names": ["Arrears"], "unit": "pounds"},
                    "note": {"title": "Note", "names": ["Note"], "unit": "text"}}}  # fmt: skip
        text = (
            "Landlord,Year,Arrears,Note\r\n"
            'Fife Council,2024/2025,"1,200","two\r\nlines"\r\n'
            "Scottish Avg,2024/2025,900,\r\n"
            "Abertay Housing Association Ltd,2024/2025,NULL,\r\n"
        )
        found = {(v.area, v.area_type, v.measure): v for v in self.read(text, spec).values}
        self.assertEqual(found["Fife", "council", "arrears"].value, 1200)
        self.assertEqual(found["Fife", "council", "arrears"].period, "2024-25")
        self.assertIn("two", found["Fife", "council", "note"].text)
        self.assertEqual(found["Scotland", "scotland", "arrears"].value, 900)
        self.assertNotIn(("Abertay Housing Association Ltd", "other", "arrears"), found)  # NULL

    def test_a_log_keeps_each_line_and_dates_read_plainly(self):
        from datetime import date, datetime

        self.assertEqual(tidy.cell(datetime(2026, 10, 1)), "2026-10-01")
        self.assertEqual(tidy.cell(date(2026, 10, 1)), "2026-10-01")
        spec = {"title": "t", "about": "a", "files": ["shr_log"], "each_row": True,
                "area": {"names": ["Landlord name"]},
                "period": {"names": ["ARC reporting year"], "kind": "financial"},
                "dims": {"field": {"title": "Field", "names": ["Datafield reference"]}},
                "measures": {"old_value": {"title": "Old", "names": ["Old value"],
                                           "unit": "number"}}}  # fmt: skip
        text = (
            "A note above\n"
            "Landlord name,ARC reporting year,Datafield reference,Old value\n"
            "Stirling Council,2025/2026,23.2 Rent due in year,24800104\n"
            "Stirling Council,2025/2026,23.2 Rent due in year,24800104\n"  # a repeat stays
            "Stirling Council,2018/19,C2.1.1 Name of subsidiary,null\n"
        )
        values = self.read(text, spec).values
        self.assertEqual([(v.area, v.period, v.dims["line"]) for v in values],
                         [("Stirling", "2025-26", "3"), ("Stirling", "2025-26", "4")])  # fmt: skip
        tidy.validate({"t": spec})
        with self.assertRaises(tidy.ShapeError):
            tidy.validate({"t": spec | {"dims": {"line": {"title": "x", "names": []}}}})

    def test_what_the_rules_lack_is_reported(self):
        text = (
            CSV.replace("Sex,", "Sex,Extra,")
            .replace("Female,", "Female,1,")
            .replace("Male,", "Other,1,")
        )
        reading = self.read(text)
        self.assertEqual(reading.unknown_columns, ["Extra"])
        self.assertEqual(reading.unknown_values, {"sex": ["Other"]})

    def test_a_missing_measure_is_a_problem(self):
        reading = self.read(CSV.replace("NoConcerns", "Renamed"))
        self.assertEqual(reading.problems, ["Missing column: NoConcerns"])
        self.assertIn("Renamed", reading.unknown_columns)

    def test_a_file_it_cant_read(self):
        with self.assertRaises(tidy.ReadError):
            self.read("a,b\n1,2\n")
        with self.assertRaises(tidy.ReadError):
            self.read(CSV + "S12000047,,Female,2013/14,1,1,1,\n")  # two figures for one thing
        with self.assertRaises(tidy.ReadError):
            self.read(CSV.replace("2014/15", "next year", 1))


class PackTests(SimpleTestCase):
    def test_the_shipped_packs_are_valid(self):
        for source in packs.TABLES:
            for number, content in packs.built_in(source):
                packs.load(content, source, number)

    def test_only_the_allowed_shape(self):
        for change in (
            {"title": "<script>"},
            {"files": []},
            {"run": "code"},
            {"period": {"names": ["Y"], "kind": "fortnight"}},
            {"lgbf_year": "guess"},
            {"measures": {"Bad Id": {"title": "x", "names": ["x"]}}},
            {"measures": {"m": {"title": "x", "names": ["x"], "dims": {"domain": "hearing"}}}},
        ):
            with self.subTest(change=change), self.assertRaises(packs.PackError):
                packs.validate(pack(reviews={**SPEC, **change}))


class BuildTests(TestCase):
    def setUp(self):
        self.pack = pack()
        self.save(CSV)

    def save(self, text):
        save_version("test_file", text.encode(), "file.csv", url="https://example.org/file.csv",
                     modified="", now=timezone.now())  # fmt: skip

    def build(self):
        return datasets.build_table("phs", "reviews", self.pack, 1)

    def test_it_loads_once_and_again_only_when_something_changes(self):
        record = self.build()
        self.assertTrue(record.ok, record.problems)
        table = SourceTable.objects.get(key="phs.reviews")
        self.assertEqual(table.row_count, SourceValue.objects.count())
        self.assertEqual(
            table.measures["no_concern"], {"title": "Speech: no concern", "unit": "count"}
        )
        self.assertEqual(table.dims["sex"]["values"], ["female", "male"])
        self.assertIsNone(self.build())
        self.save(CSV.replace("100,80", "101,80"))
        self.assertTrue(self.build().ok)
        self.assertEqual(
            SourceValue.objects.get(area="Fife", period="2013-14", measure="reviews").value, 101
        )

    def test_a_version_that_loses_a_council_is_held_back_until_accepted(self):
        self.build()
        self.save(CSV.replace("S12000047,,Female,2013/14,100,80,0,z\n", ""))
        record = self.build()
        self.assertFalse(record.ok)
        self.assertIn("No longer there: period 2013-14", record.problems)
        self.assertTrue(SourceValue.objects.filter(period="2013-14").exists())
        Acceptance.objects.create(
            source="phs.reviews",
            snapshot=record.snapshot,
            mapping_hash=record.mapping_hash,
            accepted_by="admin",
        )
        self.assertTrue(datasets.build_table("phs", "reviews", self.pack, 1, force=True).ok)
        self.assertFalse(SourceValue.objects.filter(period="2013-14").exists())

    def test_a_file_it_cant_read_keeps_the_figures(self):
        self.build()
        self.save("nothing,useful\n1,2\n")
        record = self.build()
        self.assertFalse(record.ok)
        self.assertIn("couldn't be read", record.error)
        self.assertEqual(SourceValue.objects.count(), SourceTable.objects.get().row_count)

    def test_a_new_pack_that_would_change_figures_says_so(self):
        self.build()
        spec = {**SPEC, "measures": {k: v for k, v in SPEC["measures"].items() if k != "reviews"}}
        problem, changes = datasets.changes(pack(reviews=spec))
        self.assertEqual(problem, "")
        self.assertIn("would go", changes[0])


class RebuildTests(TestCase):
    def test_differences_are_recorded_never_used(self):
        table = SourceTable.objects.create(source="phs", key="phs.child_development", title="x")
        for council, reviews, none in (("Fife", 100, 80), ("Angus", 10, 5)):
            for measure, value in (("reviews", reviews), ("no_concerns", none),
                                   ("no_concerns_not_all_valid", 0)):  # fmt: skip
                SourceValue.objects.create(table=table, area=council, area_type="council",
                                           period="2024-25", lgbf_year="2024-25",
                                           measure=measure, value=value)  # fmt: skip
            IndicatorValue.objects.create(source_row=1, price_basis="cash", code="CHN17",
                                          local_authority=council, year="2024-25",
                                          family_group="", value=0.8)  # fmt: skip
        with patch.object(rebuilds, "CHECKS", {"phs": rebuilds.CHECKS["phs"][:1]}):
            check = rebuilds.run("phs")
        self.assertEqual(check.compared, {"CHN17": {"2024-25": 2}})
        self.assertEqual([d["council"] for d in check.differences], ["Angus"])
        self.assertEqual(SourceCheck.objects.count(), 1)
        self.assertEqual(IndicatorValue.objects.get(local_authority="Angus").value, 0.8)

    def test_housing_is_rebuilt_from_each_councils_own_return(self):
        table = SourceTable.objects.create(source="shr", key="shr.charter", title="x")
        rows = (("Stirling", 2213281, 25203781, 0.087753), ("Fife", 100, 1000, 0.1),
                ("Abertay Housing Association Ltd", 5, 10, None))  # fmt: skip
        for area, arrears, due, lgbf in rows:
            kind = "other" if lgbf is None else "council"
            for measure, value in (("gross_rent_arrears_year_end", arrears),
                                   ("rent_due_in_year", due)):  # fmt: skip
                SourceValue.objects.create(table=table, area=area, area_type=kind,
                                           period="2025-26", lgbf_year="2025-26",
                                           measure=measure, value=value)  # fmt: skip
            if lgbf is not None:
                IndicatorValue.objects.create(source_row=1, price_basis="cash", code="HSN01b",
                                              local_authority=area, year="2025-26",
                                              family_group="", value=lgbf)  # fmt: skip
        logs = SourceTable.objects.create(source="shr", key="shr.corrections", title="x")
        log = (("23.2 Rent due in year", 24800104, 25203781, "1"),
               ("23.1 Gross rent arrears year end", 2176285, 2213281, "2"),
               ("C6.1 Former tenant arrears", 770131, 866927, "3"))  # fmt: skip
        for field, old, new, line in log:
            for measure, value in (("old_value", old), ("new_value", new)):
                SourceValue.objects.create(
                    table=logs, area="Stirling", area_type="council", period="2025-26",
                    lgbf_year="2025-26", measure=measure, value=value,
                    dims={"field": field, "line": line, "corrected_on": "2026-10-01"},
                )  # fmt: skip
        check = rebuilds.run("shr")
        self.assertEqual(check.compared["HSN01b"], {"2025-26": 2})
        self.assertEqual([d["council"] for d in check.differences], ["Stirling"])  # corrected
        # The old values give the LGBF's figure exactly, so the correction explains it.
        explained = check.differences[0]["explained"]
        self.assertEqual({e["field"] for e in explained},
                         {"23.2 Rent due in year", "23.1 Gross rent arrears year end"})  # fmt: skip
        from .mismatches import notes

        note = notes("HSN01b")["Stirling", "2025-26"][0]
        self.assertIn("corrected 23.1 Gross rent arrears year end from 2,176,285 to 2,213,281 on "
                      "1 October 2026", note)  # fmt: skip
        self.assertIn("the LGBF's is matched exactly", note)

    def test_a_correction_that_doesnt_give_the_lgbfs_figure_explains_nothing(self):
        table = SourceTable.objects.create(source="shr", key="shr.charter", title="x")
        logs = SourceTable.objects.create(source="shr", key="shr.corrections", title="x")
        for measure, value in (("gross_rent_arrears_year_end", 100), ("rent_due_in_year", 1000)):
            SourceValue.objects.create(table=table, area="Fife", area_type="council",
                                       period="2025-26", lgbf_year="2025-26",
                                       measure=measure, value=value)  # fmt: skip
        IndicatorValue.objects.create(source_row=1, price_basis="cash", code="HSN01b",
                                      local_authority="Fife", year="2025-26", family_group="",
                                      value=0.5)  # fmt: skip
        SourceValue.objects.create(table=logs, area="Fife", area_type="council", period="2025-26",
                                   lgbf_year="2025-26", measure="old_value", value=120,
                                   dims={"field": "23.1 Gross rent arrears year end",
                                         "line": "1"})  # fmt: skip
        check = rebuilds.run("shr")
        self.assertEqual(check.differences[0]["explained"], [])


class FetchTests(TestCase):
    def test_a_file_is_saved_when_it_changes_and_only_from_its_own_host(self):
        item = public.files_of("phs")[0]
        listing = json.dumps({"result": {"url": f"https://{public.PHS}/x/file.csv"}}).encode()
        answers = {"api": (listing, ""), "file": (b"CA,FinancialYear\nS12000047,2024/25\n", "")}

        def download(url, host, since=""):
            self.assertEqual(host, public.PHS)
            return answers["api" if "/api/" in url else "file"]

        with patch.object(public, "download", side_effect=download):
            self.assertTrue(public.save(item, timezone.now()))
            self.assertFalse(public.save(item, timezone.now()))  # the same again
        self.assertEqual(Snapshot.objects.get(source=item.key).encoding, "csv")

        listing = json.dumps({"result": {"url": "https://elsewhere.example/file.csv"}}).encode()
        with patch.object(public, "download", side_effect=lambda url, host, since="": (
            listing, "") if "/api/" in url else real_download(url, host, since)):  # fmt: skip
            with self.assertRaises(ValueError):
                public.save(item, timezone.now())

    def test_a_file_found_by_its_title_on_a_page(self):
        page = (
            b'<a href="/media/abc/charter-data-correction-log-20261102.xlsx">Charter Data '
            b"Correction Log <span>XLSX 143KB</span> First published: 5 Oct 2026</a>"
            b'<a href="/media/def/log-2019.xlsx">Charter Data Correction Log 2019-20 - 2024-25'
            b" XLSX</a>"
            b'<a href="/media/ghi/stock-2019-20-to-2026-27.xlsx">&#8203;Stock Data All Social '
            b"Landlords Complete Dataset 2019-20 to 2026-27 XLSX 7MB</a>"
        )

        def download(url, host, since=""):
            self.assertEqual(host, public.SHR_SITE)
            return page, ""

        latest = public.Linked(public.SHR_SITE, public.STATISTICS, "Charter Data Correction Log")
        stock = public.Linked(
            public.SHR_SITE,
            public.STATISTICS,
            "Stock Data All Social Landlords Complete Dataset",
            starts=True,
        )
        with patch.object(public, "download", side_effect=download):
            self.assertEqual(
                latest.address()[0],
                f"https://{public.SHR_SITE}/media/abc/charter-data-correction-log-20261102.xlsx",
            )
            self.assertTrue(stock.address()[0].endswith("stock-2019-20-to-2026-27.xlsx"))
            # Two links fit, or none: nothing is fetched
            vague = public.Linked(public.SHR_SITE, public.STATISTICS, "Charter Data",
                                  starts=True)  # fmt: skip
            with self.assertRaisesRegex(ValueError, "2 links"):
                vague.address()
            with self.assertRaisesRegex(ValueError, "0 links"):
                public.Linked(public.SHR_SITE, public.STATISTICS, "Rent").address()
        elsewhere = b'<a href="https://elsewhere.example/x.xlsx">Charter Data Correction Log</a>'
        with patch.object(public, "download", return_value=(elsewhere, "")):
            with self.assertRaisesRegex(ValueError, "another site"):
                latest.address()

    def test_a_file_at_a_fixed_address(self):
        item = next(f for f in public.files_of("shr") if f.key == "shr_charter")
        seen = []

        def download(url, host, since=""):
            seen.append((url, host))
            return b"Form type,Financial year,Landlord name\n", ""

        with patch.object(public, "download", side_effect=download):
            self.assertTrue(public.save(item, timezone.now()))
        self.assertEqual(seen, [(f"https://{public.SHR}/csv/charter_all_years.csv", public.SHR)])


class PageTests(SignedIn, TestCase):
    def setUp(self):
        super().setUp()
        save_version("test_file", CSV.encode(), "file.csv", url="https://example.org/file.csv",
                     modified="", now=timezone.now())  # fmt: skip

    def test_the_data_page_shows_tables_and_a_held_one_can_be_accepted(self):
        self.pack = pack()
        self.assertTrue(datasets.build_table("phs", "reviews", self.pack, 1).ok)
        page = self.client.get("/data/")
        self.assertContains(page, "Public Health Scotland")
        self.assertContains(page, "Reviews")
        smaller = CSV.replace("S12000047,,Female,2013/14,100,80,0,z\n", "").encode()
        save_version("test_file", smaller, "file.csv", url="https://example.org/file.csv",
                     modified="", now=timezone.now())  # fmt: skip
        held = datasets.build_table("phs", "reviews", self.pack, 1)
        self.assertContains(self.client.get("/data/"), "Held back")
        with patch.object(datasets.packs, "active_pack") as active:
            active.return_value.content, active.return_value.number = self.pack, 1
            with patch.object(datasets.packs, "TABLES", ("phs",)):
                response = self.client.post("/data/phs.reviews/accept", {"build": held.pk})
        self.assertRedirects(response, "/data/")
        self.assertFalse(SourceValue.objects.filter(period="2013-14").exists())
