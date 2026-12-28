"""Sources read whole by tables: areas, periods, the reader, the packs, builds and checks."""

import gzip
import io
import json
import urllib.error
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
from .models import (
    Acceptance,
    IndicatorValue,
    SourceCheck,
    SourceRevision,
    SourceTable,
    SourceValue,
)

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

    def test_yearly_tables_two_line_headers_repeats_and_years_across(self):
        spec = {"title": "t", "about": "a", "files": ["sepa_waste_2021"],
                "area": {"names": ["Local Authority"]}, "header_lines": 2,
                "period_of_file": {"kind": "calendar", "files": {"sepa_waste_2021": "2020"}},
                "lgbf_year": "year_starts",
                "dims": {"version": {"title": "V", "names": [],
                                     "values": {"original": ["o"], "revised": ["r"]}}},
                "measures": {
                    "o.generated": {"title": "G", "names": ["Generated (tonnes) Original"],
                                    "measure": "generated", "dims": {"version": "original"}},
                    "r.generated": {"title": "G", "names": ["Generated (tonnes) Revised"],
                                    "measure": "generated",
                                    "dims": {"version": "revised"}}}}  # fmt: skip
        text = (
            "Table 15. Revisions to 2020\n"
            "Local Authority,Generated (tonnes),\n"
            ",Original,Revised\n"
            "Orkney Islands,8481,7680\n"
            "Total Scotland,2429057,2428271\n"
        )
        tidy.validate({"t": spec})
        reading = tidy.read(text.encode(), "csv", spec, COUNCILS, "sepa_waste_2021")
        found = {(v.area, v.dims["version"]): (v.period, v.year, v.value) for v in reading.values}
        self.assertEqual(found["Orkney Islands", "revised"], ("2020", "2020-21", 7680))
        self.assertEqual(found["Scotland", "original"][2], 2429057)
        with self.assertRaisesRegex(tidy.ReadError, "no period"):
            tidy.read(text.encode(), "csv", spec, COUNCILS, "sepa_waste_2022")

        # The second column of a repeated name: last year's rate beside this year's
        repeat = {"title": "t", "about": "a", "files": ["sepa_waste_2017"],
                  "area": {"names": ["Local Authority"]},
                  "period_of_file": {"kind": "calendar", "files": {"sepa_waste_2017": "2016"}},
                  "measures": {"rate": {"title": "R", "names": ["Percentage Recycled (%)"],
                                        "unit": "percent", "occurrence": 2}},
                  "ignore": ["Percentage Recycled (%)", "Generated (tonnes)"]}  # fmt: skip
        text = (
            "Local Authority,Generated (tonnes),Percentage Recycled (%),Percentage Recycled (%)\n"
        )
        text += "Angus,52541,59.1,54.7\n"
        values = tidy.read(text.encode(), "csv", repeat, COUNCILS, "sepa_waste_2017").values
        self.assertEqual([(v.period, v.value) for v in values], [("2016", 54.7)])

        across = {"title": "t", "about": "a", "files": ["sepa_waste_2025"],
                  "periods_across": {"kind": "calendar"}, "lgbf_year": "year_starts",
                  "dims": {"category": {"title": "C", "names": ["Waste category"]}},
                  "measures": {"tonnes": {"title": "T", "names": [],
                                          "unit": "tonnes"}}}  # fmt: skip
        tidy.validate({"t": across})
        text = "Waste category,2011,2012\nGlass wastes,93047.91,88030.43\nTotal,10,20\n"
        values = tidy.read(text.encode(), "csv", across, COUNCILS).values
        self.assertEqual(
            [(v.area, v.period, v.year, v.dims["category"], v.value) for v in values][:2],
            [("Scotland", "2011", "2011-12", "Glass wastes", 93047.91),
             ("Scotland", "2012", "2012-13", "Glass wastes", 88030.43)],
        )  # fmt: skip
        with self.assertRaises(tidy.ShapeError):
            tidy.validate({"t": across | {"period_is": "2011"}})  # one way only

    def test_two_tables_on_one_sheet_and_notes_on_years(self):
        """Engine 10: the earnings survey's sheet, thousands then percentages, no line between."""
        text = (
            "Table 5.7.1: Employees earning less than the Real Living Wage\n"
            "Number ['000] of employees earning less than the Real Living Wage by local authority\n"
            "Local Authority,2024 [r],2025 [p],Annual Change,Notes\n"
            "Fife,23,[c],1,[Note 16] applies\n"
            "All,300,286,-6,\n"
            "Proportion [%] of employees earning less than the Real Living Wage\n"
            "Local Authority,2024 [r],2025 [p],Annual Change,Notes\n"
            "Fife,13.5,12.4,-1.1,\n"
        )

        def spec(start, end=""):
            found = {"title": "t", "about": "a", "files": ["ashe_tables"],
                     "section": {"from": start} | ({"to": end} if end else {}),
                     "area": {"names": ["Local Authority"], "scotland": ["All"]},
                     "periods_across": {"kind": "calendar"}, "lgbf_year": "year_ends",
                     "measures": {"n": {"title": "N", "names": [], "unit": "number"}},
                     "ignore": ["Annual Change", "Notes"]}  # fmt: skip
            tidy.validate({"t": found})
            return found

        number = tidy.read(text.encode(), "csv", spec("Number of employees", "Proportion"),
                           COUNCILS)  # fmt: skip
        found = {(v.area, v.period): (v.year, v.value, v.flag) for v in number.values}
        self.assertEqual(found["Fife", "2024"], ("2023-24", 23, "r"))
        self.assertEqual(found["Fife", "2025"], ("2024-25", None, "[c]"))  # its own symbol wins
        self.assertEqual(found["Scotland", "2025"], ("2024-25", 286, "p"))
        self.assertEqual(len(found), 4)  # nothing from the table below
        self.assertEqual(number.place["line"], 3)  # counted from the sheet's top
        share = tidy.read(text.encode(), "csv", spec("Proportion"), COUNCILS).values
        self.assertEqual([(v.area, v.period, v.value) for v in share][:1], [("Fife", "2024", 13.5)])
        with self.assertRaisesRegex(tidy.ReadError, "No sheet"):
            tidy.read(text.encode(), "csv", spec("Median pay"), COUNCILS)
        with self.assertRaisesRegex(tidy.ReadError, "Two lines"):
            tidy.read(text.encode(), "csv", spec("Local Authority"), COUNCILS)
        with self.assertRaises(tidy.ShapeError):
            tidy.validate({"t": spec("x") | {"section": {}}})  # engine 11 allows `to` alone

    def test_engine_13_finds_a_renumbered_table_by_its_heading(self):
        # Homelessness: a table's number changes from year to year, and a year follows its words.
        text = (
            "Table 7a: Number of live cases at 31 March: 2003 to 2026\n\n"
            "Local Authority,2025,2026\nFife,10,12\nScotland,100,120\n"
            "Table 7b: Number of live cases at 31 March as a proportion of all live cases\n"
            "Local Authority,2025,2026\nFife,0.1,0.1\n"
        )
        spec = {"title": "t", "about": "a", "files": ["hl_series"],
                "section": {"from": "Table {n}: Number of live cases at 31 March: {year}",
                            "to": "Table {n}"},
                "area": {"names": ["Local Authority"], "scotland": ["Scotland"]},
                "periods_across": {"kind": "calendar"}, "lgbf_year": "year_ends",
                "measures": {"n": {"title": "N", "names": [], "unit": "count"}}}  # fmt: skip
        tidy.validate({"t": spec})
        found = {(v.area, v.period): (v.year, v.value)
                 for v in tidy.read(text.encode(), "csv", spec, COUNCILS).values}  # fmt: skip
        self.assertEqual(found, {("Fife", "2025"): ("2024-25", 10),
                                 ("Fife", "2026"): ("2025-26", 12),
                                 ("Scotland", "2025"): ("2024-25", 100),
                                 ("Scotland", "2026"): ("2025-26", 120)})  # fmt: skip
        self.assertFalse(tidy.starts(["Table 12: Number of live"], "Table {n}: Number of lives"))
        self.assertTrue(tidy.starts(["Table 12b: x"], "Table {n}"))
        self.assertFalse(tidy.starts(["Tables: x"], "Table {n}"))

    def test_engine_13_reads_marks_and_a_periods_note(self):
        # Non-domestic rates: "[a]" is a mark, never words; "2025-2026 [n]" is provisional.
        spec = {"title": "t", "about": "a", "files": ["ndr"],
                "area": {"names": ["Council area code"], "by": "code"},
                "period": {"names": ["Financial year"], "kind": "financial"},
                "measures": {"gross": {"title": "Gross", "names": ["Gross"], "unit": "pounds"},
                             "local": {"title": "Local", "names": ["Local"], "unit": "pounds"}},
                "ignore": ["Council area"]}  # fmt: skip
        tidy.validate({"t": spec})
        text = (
            "Council area code,Council area,Financial year,Gross,Local\n"
            "S12000047,Fife,2015-2016,100,[a]\nS12000047,Fife,2025-2026 [n],120,<4\n"
        )
        found = {(v.period, v.measure): (v.value, v.text, v.flag)
                 for v in tidy.read(text.encode(), "csv", spec, COUNCILS).values}  # fmt: skip
        self.assertEqual(found["2015-16", "local"], (None, "", "[a]"))
        self.assertEqual(found["2025-26", "gross"], (120, "", "n"))
        self.assertEqual(found["2025-26", "local"], (None, "", "<4"))  # its own mark wins
        # A pack for an older engine reads as it always did, so its saved figures never change.
        older = {(v.period, v.measure): (v.value, v.text, v.flag)
                 for v in tidy.read(text.replace("2025-2026 [n]", "2025-2026").encode(), "csv",
                                    spec, COUNCILS, engine=12).values}  # fmt: skip
        self.assertEqual(older["2015-16", "local"], (None, "[a]", ""))
        self.assertEqual(tidy.period("2019 Quarter 1", "quarter"), "2019-Q1")

    def test_a_sheet_is_named_by_whole_words(self):
        spec = {"title": "t", "about": "a", "files": ["f_x"], "sheet": ["Table 1"],
                "area": {"names": ["LA"]}, "period_is": "2025",
                "measures": {"n": {"title": "N", "names": ["N"]}}}  # fmt: skip
        book = {"Table 15": [["LA", "N"], ["Fife", "1"]], "Table 1": [["LA", "N"], ["Fife", "2"]]}
        self.assertEqual(tidy.find_header(book, spec), ("Table 1", 0))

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


class ScotlandOnlyTests(SimpleTestCase):
    """Engine 11: a UK-wide table read for Scotland only, Scotland's line having no code."""

    SPEC = {
        "title": "Emissions", "about": "Test.", "files": ["test_file"], "sheet": ["1_1"],
        "area": {"names": ["Code"], "by": "code", "flag": ["Name"],
                 "scotland": ["Scotland Total"], "only": "scotland"},
        "period": {"names": ["Year"], "kind": "calendar"}, "lgbf_year": "year_starts",
        "measures": {"total": {"title": "Total", "names": ["Total"], "unit": "number"}},
    }  # fmt: skip

    def test_other_countries_are_left_out_and_scotland_is_found_by_name(self):
        text = (
            "Name,Code,Year,Total\n"
            "Darlington,E06000005,2024,10\n"
            "Fife,S12000047,2024,20\n"
            "Unallocated,,2024,30\n"
            "Scotland Total,,2024,40\n"
        )
        values = tidy.read_rows(
            *self.rows(text), self.SPEC, COUNCILS, {"sheet": "", "line": 1}
        ).values
        self.assertEqual({(v.area, v.year, v.value) for v in values},
                         {("Fife", "2024-25", 20), ("Scotland", "2024-25", 40)})  # fmt: skip
        tidy.validate({"t": self.SPEC})
        with self.assertRaises(tidy.ShapeError):
            tidy.validate({"t": {**self.SPEC, "area": {**self.SPEC["area"], "only": "uk"}}})

    def rows(self, text):
        rows = [line.split(",") for line in text.strip().split("\n")]
        return rows[0], rows[1:]

    def test_only_the_named_sheets_are_read(self):
        with patch("python_calamine.CalamineWorkbook.from_filelike") as opened:
            opened.return_value.sheet_names = ["Cover", "1_1", "1_2", "5_1"]
            opened.return_value.get_sheet_by_name.return_value.to_python.return_value = [["x"]]
            self.assertEqual(list(tidy.sheets(b"", "xlsx", ["1_1"])), ["1_1"])
            self.assertEqual(len(tidy.sheets(b"", "xlsx")), 4)

    def test_a_member_may_be_any_of_a_few_names_but_only_one_file(self):
        import io
        import zipfile

        def archive(*names):
            out = io.BytesIO()
            with zipfile.ZipFile(out, "w") as found:
                for name in names:
                    found.writestr(name, "laua\n")
            return out.getvalue()

        homes = ["laua_coverage_res", "laua_res_coverage"]
        self.assertEqual(
            tidy.member(archive("x_laua_coverage_r02.csv", "x_laua_coverage_res_r02.csv"), homes)[
                1
            ],
            "csv",
        )
        with self.assertRaises(tidy.ReadError):
            tidy.member(archive("a_laua_res_coverage.csv", "b_laua_coverage_res.csv"), homes)
        spec = {**self.SPEC, "member": homes}
        tidy.validate({"t": spec})
        with self.assertRaises(tidy.ShapeError):
            tidy.validate({"t": {**spec, "member": ["laua(res|x)"]}})
        with self.assertRaises(tidy.ShapeError):
            tidy.validate(
                {
                    "t": {
                        **spec,
                        "dims": {
                            "service": {
                                "title": "S",
                                "names": [],
                                "values": {"4G": ["4G"]},
                                "first": "5G",
                            }
                        },
                    }
                }
            )

    def test_years_across_after_each_measures_words(self):
        spec = {
            "title": "Children", "about": "Test.", "files": ["test_file"],
            "area": {"names": ["Area Code"], "by": "code", "only": "scotland"},
            "periods_across": {"kind": "financial", "measures": {
                "children": "Number of children", "share": "Percentage of children"}},
            "measures": {"share": {"title": "%", "names": [], "unit": "fraction"},
                         "children": {"title": "Children", "names": [], "unit": "count"}},
            "ignore": ["Local Authority"],
        }  # fmt: skip
        tidy.validate({"t": spec})
        header = [
            "Local Authority [note 2]",
            "Area Code",
            "Number of children \nFYE 2024",
            "Number of children \nFYE 2025",
            "Percentage of children \nFYE 2025\n(%)\n[note 3]",
        ]
        rows = [["United Kingdom", "K02000001", "9", "9", "0.3"],
                ["Fife", "S12000047", "100", "[x]", "0.17"]]  # fmt: skip
        values = tidy.read_rows(header, rows, spec, COUNCILS).values
        found = {(v.measure, v.period, v.year): (v.value, v.flag) for v in values}
        self.assertEqual(found, {
            ("children", "2023-24", "2023-24"): (100, ""),
            ("children", "2024-25", "2024-25"): (None, "[x]"),
            ("share", "2024-25", "2024-25"): (0.17, ""),
        })  # fmt: skip
        self.assertEqual(tidy.period("FYE 2025", "financial"), "2024-25")
        with self.assertRaises(tidy.ShapeError):
            tidy.validate({"t": {**spec, "periods_across": {"kind": "financial"}}})

    def test_a_line_repeated_word_for_word_is_one_but_two_that_differ_are_refused(self):
        spec = {
            "title": "Levels", "about": "Test.", "files": ["test_file"],
            "area": {"names": ["Local Authority"], "by": "name"},
            "period": {"names": ["Year"], "kind": "academic"},
            "dims": {"simd": {"title": "SIMD", "names": ["SIMD"]}},
            "measures": {"share": {"title": "%", "names": ["Numeracy"], "unit": "percent"}},
        }  # fmt: skip
        header = ["Year", "Local Authority", "SIMD", "Numeracy"]
        same = [["2019-20", "Fife", "Q2", "[w]"], ["2019-20", "Fife", "Q2", "[w]"]]
        self.assertEqual(len(tidy.read_rows(header, same, spec, COUNCILS).values), 1)
        with self.assertRaisesRegex(tidy.ReadError, "Two figures"):
            tidy.read_rows(header, [same[0], ["2019-20", "Fife", "Q2", "50"]], spec, COUNCILS)

    def test_a_breakdown_may_be_given_by_where_each_table_lies(self):
        spec = {
            "title": "Attendance", "about": "Test.", "files": ["test_file"],
            "period_is": "2025-26",
            "area": {"names": ["Local Authority"], "by": "name"},
            "dims": {"sector": {"title": "Sector", "names": [],
                                "values": {"Primary": ["Primary"], "Secondary": ["Secondary"]},
                                "parts": {"Primary": {"from": "Table 2.10a", "to": "Table 2.10b"},
                                          "Secondary": {"from": "Table 2.10b"}}}},
            "measures": {"share": {"title": "%", "names": ["Female"], "unit": "percent"}},
        }  # fmt: skip
        tidy.validate({"t": spec})
        rows = [
            ["Table 2.10a: primary"],
            ["Local Authority", "Female"],
            ["Fife", "93.1"],
            ["Table 2.10b: secondary"],
            ["Local Authority", "Female"],
            ["Fife", "89.5"],
        ]
        content = "\n".join(",".join(r) for r in rows).encode()
        found = tidy.read(content, "csv", spec, COUNCILS, "test_file").values
        self.assertEqual(
            sorted((v.dims["sector"], v.value) for v in found),
            [("Primary", 93.1), ("Secondary", 89.5)],
        )
        spec["dims"]["sector"]["names"] = ["Sector"]
        with self.assertRaises(tidy.ShapeError):
            tidy.validate({"t": spec})

    def test_a_council_column_without_a_heading_is_found_by_its_names(self):
        spec = {
            "title": "Exclusions", "about": "Test.", "files": ["test_file"],
            "period_is": "2024-25",
            "area": {"names": ["Local Authority"], "by": "name", "unnamed": True},
            "measures": {"cases": {"title": "Cases", "names": ["Exclusion Cases"]}},
        }  # fmt: skip
        tidy.validate({"t": spec})
        text = b",,Exclusion Cases\nTable 23,Fife,34\n,Angus,5\n"
        found = tidy.read(text, "csv", spec, COUNCILS, "test_file").values
        self.assertEqual(sorted((v.area, v.value) for v in found), [("Angus", 5), ("Fife", 34)])
        with self.assertRaisesRegex(tidy.ReadError, "area"):
            tidy.read(text, "csv", {**spec, "area": {**spec["area"], "unnamed": False}}, COUNCILS)

    def test_councils_as_columns_are_read_a_line_per_council(self):
        spec = {
            "title": "Applications", "about": "Test.", "files": ["test_file"],
            "area": {"names": [], "by": "name", "scotland": ["Scotland"]},
            "areas_across": {"until_blank": True, "ends_at": ["compared with"]},
            "period": {"names": ["Quarter"], "kind": "quarter"}, "lgbf_year": "same",
            "measures": {"applications": {"title": "Applications", "names": []}},
        }  # fmt: skip
        tidy.validate({"t": spec})
        text = (
            b"Table 1,,,,\nQuarter,Scotland [note 1],Fife,Angus,Moray\n"
            b"Jan-Mar 2025,100,10,5,1\nApr-Jun 2025,110,11,6,2\n"
            b"Apr-Jun 2025 compared with Apr-Jun 2024,10,1,1,1\n,,,,\n"
            b"Quarter,Male,Female,,\nApr-Jun 2025,50,60,,\n"
        )  # fmt: skip
        found = tidy.read(text, "csv", spec, COUNCILS, "test_file").values
        self.assertEqual(
            sorted((v.area, v.period, v.year, v.value) for v in found if v.area == "Fife"),
            [("Fife", "2025-Q1", "2024-25", 10), ("Fife", "2025-Q2", "2025-26", 11)],
        )
        self.assertEqual(len(found), 8)  # Scotland and three councils, two quarters

    def test_a_label_column_names_each_measure_of_councils_as_columns(self):
        spec = {
            "title": "Budgets", "about": "Test.", "files": ["test_file"],
            "area": {"names": [], "by": "name", "scotland": ["Scotland"]},
            "areas_across": {"label": ["Category"]},
            "period": {"names": ["Year"], "kind": "financial"}, "lgbf_year": "same",
            "measures": {
                "spent": {"title": "Spent", "names": ["Spent"], "unit": "pounds"},
                "budget": {"title": "Budget", "names": ["Allocated + underspend"]},
            },
        }  # fmt: skip
        tidy.validate({"t": spec})
        text = (
            b"Year,Category,Scotland,Fife,Angus,Moray,Highland\n"
            b"2024-25,Allocated + underspend,100,10,20,30,40\n2024-25,Spent,90,9,18,27,36\n"
        )
        found = {(v.area, v.measure): v.value
                 for v in tidy.read(text, "csv", spec, COUNCILS, "test_file").values}  # fmt: skip
        self.assertEqual((found["Fife", "spent"], found["Angus", "budget"]), (9, 20))
        unnamed = {**spec, "areas_across": {"unnamed_label": True}}
        tidy.validate({"t": unnamed})
        found = tidy.read(text.replace(b"Category", b""), "csv", unnamed, COUNCILS).values
        self.assertEqual(len(found), 10)
        with self.assertRaises(tidy.ShapeError):  # two measures need a column naming them
            tidy.validate({"t": {**spec, "areas_across": {}}})

    def test_months_and_quarters_are_read_in_their_publishers_words(self):
        self.assertEqual(tidy.period("Apr 2021", "month"), "2021-04")
        self.assertEqual(tidy.period("September 2024", "month"), "2024-09")
        self.assertEqual(tidy.period("Oct-Dec 2025", "quarter"), "2025-Q4")
        self.assertEqual(tidy.period("2025 Q1", "quarter"), "2025-Q1")
        with self.assertRaises(ValueError):
            tidy.period("Apr-Jul 2025", "quarter")
        self.assertEqual(tidy.lgbf_year("2026-Q1", "quarter", "same"), "2025-26")

    def test_years_side_by_side_in_blocks_are_read_a_line_per_year(self):
        spec = {
            "title": "Planning", "about": "Test.", "files": ["test_file"],
            "area": {"names": ["Planning Authority"], "by": "name", "scotland": ["SCOTLAND"],
                     "drop_notes": True},
            "blocks": {"years": -1, "measures": 1, "kind": "financial",
                       "spellings": {"20223/24": "2023/24"}},
            "lgbf_year": "same",
            "measures": {
                "number": {"title": "Number", "names": ["Number"]},
                "weeks": {"title": "Weeks", "names": ["Average"]},
                "weeks_pa": {"title": "Weeks, agreed", "names": ["Average"], "occurrence": 2},
            },
        }  # fmt: skip
        tidy.validate({"t": spec})
        text = (
            b",2024/25 16,,,20223/24,,\n"
            b"Planning Authority,Group,,,Group,,\n"
            b",Number,Average,Average,Number,Average,Average\n"
            b"Fife,10,8.5,4,12,9,5\nMoray2,3,7,,4,6,\nSCOTLAND,100,8,4,110,8.1,4.2\n"
        )  # fmt: skip
        found = {(v.area, v.period, v.measure): v.value
                 for v in tidy.read(text, "csv", spec, COUNCILS, "test_file").values}  # fmt: skip
        self.assertEqual(found["Fife", "2024-25", "weeks"], 8.5)
        self.assertEqual(found["Fife", "2023-24", "weeks_pa"], 5)
        self.assertEqual(found["Moray", "2023-24", "number"], 4)  # "Moray2": a footnote
        self.assertEqual(found["Scotland", "2024-25", "number"], 100)
        with self.assertRaisesRegex(tidy.ReadError, "isn't|year"):  # never guessed
            tidy.read(text, "csv", {**spec, "blocks": {**spec["blocks"], "spellings": {}}},
                      COUNCILS)  # fmt: skip

    def test_an_answer_a_line_with_years_or_groups_across_is_read(self):
        measures = {
            "satisfied": {"title": "Satisfied", "names": ["Libraries - Very/fairly satisfied"],
                          "unit": "fraction"},
            "base": {"title": "Asked", "names": ["Base - Libraries", "Libraries - Base"]},
        }  # fmt: skip
        spec = {
            "title": "Survey", "about": "Test.", "files": ["test_file"],
            "area": {"names": ["Council"], "by": "name", "scotland": ["Scotland"]},
            "answers": {"label": ["Response"], "across": "period", "kind": "calendar",
                        "skip": ["Libraries - All"]},
            "lgbf_year": "none", "measures": measures,
        }  # fmt: skip
        tidy.validate({"t": spec})
        text = (
            b"Title,,,\nCouncil,Response,2007/2008,2024\n"
            b"Fife,Libraries - Very/fairly satisfied,0.5,[u]\nFife,Libraries - All,1,1\n"
            b"Fife,Base - Libraries,700,300\nScotland,Libraries - Very/fairly satisfied,0.6,0.7\n"
        )  # fmt: skip
        found = {(v.area, v.period, v.measure): v.value
                 for v in tidy.read(text, "csv", spec, COUNCILS, "test_file").values}  # fmt: skip
        self.assertEqual(found["Fife", "2007-2008", "satisfied"], 0.5)  # two years pooled
        self.assertEqual(found["Fife", "2024", "base"], 300)
        self.assertIsNone(found["Fife", "2024", "satisfied"])  # [u]: too few answers
        with self.assertRaisesRegex(tidy.ReadError, "Unknown line"):  # never guessed
            tidy.read(text.replace(b"Base - Libraries", b"Libraries - Asked"), "csv", spec,
                      COUNCILS)  # fmt: skip
        groups = {
            **spec, "answers": {"label": ["Response"], "across": "sex"},
            "dims": {"sex": {"title": "Sex", "names": [], "totals": ["All"]}},
            "period_is": "2024",
        }  # fmt: skip
        tidy.validate({"t": groups})
        text = (b"Council,Response,Male,Female,All\n"
                b"Fife,Libraries - Very/fairly satisfied,0.4,0.6,0.5\n")  # fmt: skip
        found = {(v.dims["sex"], v.period): v.value
                 for v in tidy.read(text, "csv", groups, COUNCILS, "test_file").values}  # fmt: skip
        self.assertEqual((found["Female", "2024"], found["All", "2024"]), (0.6, 0.5))

    def test_a_councils_own_form_gives_its_council_and_drops_unfilled_lines(self):
        spec = {
            "title": "Emissions", "about": "Test.", "files": ["ccr_fife"],
            "area": {"names": [], "files": {"ccr_fife": "Fife"}},
            "period_is": "2024-25", "lgbf_year": "same", "each_row": True,
            "section": {"from": "3b Breakdown", "to": "3c"}, "ends_at_column": ["Comments"],
            "ignore": ["Comments"],
            "dims": {"source": {"title": "Source", "names": ["Emission source"], "needed": True,
                                "skip": ["Please select from drop down"]}},
            "measures": {"tonnes": {"title": "Tonnes", "names": ["Emissions (tCO2e)"],
                                    "unit": "tonnes"},
                         "unit": {"title": "Unit", "names": ["Units"], "occurrence": 2,
                                  "unit": "text"}},
        }  # fmt: skip
        tidy.validate({"t": spec})
        text = (
            b"3B a note,,,,\n3b,Breakdown of emission sources,,,\n"
            b"Emission source,Units,Units,Emissions (tCO2e),Comments,A note beside it\n"
            b"Natural gas,kWh,kg/kWh,100,,\nPlease select from drop down,,,0,,\n"
            b",,,100,,\n3c Generation,,,,\nNot this,,,5,,\n"
        )  # fmt: skip
        read = tidy.read(text, "csv", spec, COUNCILS, "ccr_fife_2024")
        found = [(v.area, v.dims["source"], v.measure, v.value or v.text) for v in read.values]
        self.assertEqual(found, [("Fife", "Natural gas", "tonnes", 100),
                                 ("Fife", "Natural gas", "unit", "kg/kWh")])  # fmt: skip
        with self.assertRaisesRegex(tidy.ReadError, "no council"):
            tidy.read(text, "csv", spec, COUNCILS, "ccr_angus_2024")
        footprint = {
            "title": "Footprint", "about": "Test.", "files": ["ccr_fife"],
            "area": {"names": [], "files": {"ccr_fife": "Fife"}}, "lgbf_year": "same",
            "period": {"names": ["Year"], "kind": "financial", "blank": ["0"]},
            "measures": {"total": {"title": "Total", "names": ["Total"], "unit": "tonnes"}},
        }  # fmt: skip
        tidy.validate({"t": footprint})
        text = b"Year,Total\n2023/24,52197\n0,49001\n0,0\n"  # a year left unfilled: never guessed
        read = tidy.read(text, "csv", footprint, COUNCILS, "ccr_fife_2024")
        self.assertEqual([(v.period, v.value) for v in read.values], [("2023-24", 52197)])

    def test_a_councils_notes_in_brackets_are_left_out_of_its_name(self):
        spec = {
            "title": "Collected", "about": "Test.", "files": ["test_file"],
            "area": {"names": [], "by": "name", "unnamed": True, "drop_notes": True,
                     "scotland": ["Scotland"]},
            "periods_across": {"kind": "financial"}, "lgbf_year": "same",
            "measures": {"share": {"title": "Share", "names": [], "unit": "percent"}},
        }  # fmt: skip
        tidy.validate({"t": spec})
        text = b"Notes,,\n,2014-15,2015-16\nScotland,95,96\nAngus (c-n),97,98\nMoray *,90,91\n"
        found = {(v.area, v.period): v.value
                 for v in tidy.read(text, "csv", spec, COUNCILS, "test_file").values}  # fmt: skip
        self.assertEqual((found["Angus", "2015-16"], found["Moray", "2014-15"]), (98, 90))

    def test_a_familys_files_each_give_their_period_and_their_layout(self):
        spec = {
            "title": "Times", "about": "Test.", "files": ["swf"],
            "family": {"read": "each", "from": "201806"},
            "period_of_file": {"kind": "quarter"}, "lgbf_year": "same",
            "area": {"names": [], "by": "name", "scotland": ["Scotland"]},
            "areas_across": {"label": ["Processing times"]},
            "measures": {"within": {"title": "Within", "names": ["Up to 15 working days"]},
                         "all": {"title": "All", "names": ["All cases"]}},
            "earlier": [{"to": "202112", "area": {"names": [], "by": "name", "unnamed": True},
                         "measures": {"within": {"title": "Within", "names": ["Up to 15"]},
                                      "all": {"title": "All", "names": ["All cases"]}}}],
        }  # fmt: skip
        tidy.validate({"t": spec})
        new = (b"Processing times,Scotland,Fife,Angus,Moray,Highland\n"
               b"Up to 15 working days,9,1,2,3,3\nAll cases,18,2,4,6,6\n")  # fmt: skip
        old = b",Up to 15,All cases\nFife,5,7\nAngus,1,2\n"
        found = tidy.read(new, "csv", spec, COUNCILS, "swf_202606").values
        self.assertIn(("Fife", "2026-Q2", 1), {(v.area, v.period, v.value) for v in found})
        found = tidy.read(old, "csv", spec, COUNCILS, "swf_201912").values
        self.assertEqual(
            sorted((v.area, v.period, v.measure, v.value) for v in found)[:2],
            [("Angus", "2019-Q4", "all", 2), ("Angus", "2019-Q4", "within", 1)],
        )
        self.assertEqual(tidy.period_of_key("dhp_202603", "financial"), "2025-26")
        self.assertTrue(tidy.in_range("201806", spec["family"]))
        self.assertFalse(tidy.in_range("201803", spec["family"]))
        with self.assertRaises(tidy.ShapeError):  # each needs its periods from the keys
            tidy.validate({"t": {k: v for k, v in spec.items() if k != "period_of_file"}})

    def test_a_calendar_year_among_financial_years_keeps_its_own_period(self):
        spec = {
            "title": "Integration", "about": "Test.", "files": ["test_file"],
            "area": {"names": ["Partnership"], "by": "name"},
            "period": {"names": ["Year"], "kind": "financial",
                       "also": {"kind": "calendar", "lgbf_year": "year_starts"}},
            "lgbf_year": "same",
            "measures": {"rate": {"title": "Rate", "names": ["Rate"]}},
        }  # fmt: skip
        tidy.validate({"t": spec})
        text = b"Year,Partnership,Rate\n2024/25,Fife,132.7\n2025,Fife,136.6\n"
        found = tidy.read(text, "csv", spec, COUNCILS, "test_file").values
        self.assertEqual(sorted((v.period, v.year) for v in found),
                         [("2024-25", "2024-25"), ("2025", "2025-26")])  # fmt: skip
        with self.assertRaisesRegex(tidy.ReadError, "period"):
            tidy.read(text, "csv", {**spec, "period": {"names": ["Year"], "kind": "financial"}},
                      COUNCILS)  # fmt: skip
        with self.assertRaises(tidy.ShapeError):
            tidy.validate(
                {"t": {**spec, "period": {**spec["period"], "also": {"kind": "financial"}}}}
            )

    def test_of_sheets_that_fit_equally_the_one_named_exactly_is_read(self):
        from openpyxl import Workbook

        book = Workbook()
        book.active.title = "Data"
        book.create_sheet("DATA_NI20")
        for sheet, rate in (("Data", "1"), ("DATA_NI20", "2")):
            book[sheet].append(["Partnership", "Rate"])
            book[sheet].append(["Fife", rate])
        content = io.BytesIO()
        book.save(content)
        spec = {
            "title": "Integration", "about": "Test.", "files": ["test_file"], "sheet": ["Data"],
            "period_is": "2025", "area": {"names": ["Partnership"], "by": "name"},
            "measures": {"rate": {"title": "Rate", "names": ["Rate"]}},
        }  # fmt: skip
        found = tidy.read(content.getvalue(), "xlsx", spec, COUNCILS, "test_file").values
        self.assertEqual([v.value for v in found], [1])
        with self.assertRaisesRegex(tidy.ReadError, "Two sheets"):
            tidy.read(content.getvalue(), "xlsx", {**spec, "sheet": ["Data", "DATA_NI20"]},
                      COUNCILS)  # fmt: skip

    def test_a_repeat_of_a_column_may_be_ignored_by_its_number(self):
        spec = {
            "title": "Participation", "about": "Test.", "files": ["test_file"],
            "area": {"names": ["Code"], "by": "code"},
            "period": {"names": ["Year"], "kind": "calendar"}, "lgbf_year": "year_ends",
            "measures": {"cohort": {"title": "People", "names": ["Total Cohort"]},
                         "share": {"title": "%", "names": ["% Participating"], "unit": "percent"}},
            "ignore": ["Name", "Total Cohort#2"],
        }  # fmt: skip
        tidy.validate({"t": spec})
        header = ["Year", "Name", "Code", "Total Cohort", "Total Cohort", "% Participating"]
        values = tidy.read_rows(header, [["2026", "Fife", "S12000047", "10", "10", "90"]], spec,
                                COUNCILS).values  # fmt: skip
        self.assertEqual({(v.measure, v.year, v.value) for v in values},
                         {("cohort", "2025-26", 10), ("share", "2025-26", 90)})  # fmt: skip
        with self.assertRaisesRegex(tidy.ReadError, "Two columns"):
            tidy.read_rows(header, [], {**spec, "ignore": ["Name"]}, COUNCILS)

    def test_measure_words_after_the_year_and_a_table_above_its_notes(self):
        spec = {
            "title": "Care", "about": "Test.", "files": ["test_file"],
            "area": {"names": ["Local authority"], "by": "name"}, "section": {"to": "Note number"},
            "periods_across": {"kind": "calendar", "measures": {
                "rate": ["Rate per 1,000", "Rate"], "people": "Number"}},
            "lgbf_year": "year_ends",
            "measures": {"rate": {"title": "Rate", "names": [], "unit": "rate"},
                         "people": {"title": "People", "names": [], "unit": "count"}},
        }  # fmt: skip
        tidy.validate({"t": spec})
        rows = [["Local authority", "2021   Number", "2021 Rate per 1,000", "2025 Rate [Note 1]"],
                ["Fife", "31", "1.7", "2.4"], ["Note number", "Note detail", "", ""],
                ["[Note 1]", "9", "9", "9"]]  # fmt: skip
        book, skipped = tidy.section({"Table 14": rows}, spec)
        self.assertEqual(skipped, {"Table 14": 0})
        found = tidy.read_rows(book["Table 14"][0], book["Table 14"][1:], spec, COUNCILS).values
        self.assertEqual({(v.measure, v.period, v.year, v.value) for v in found}, {
            ("people", "2021", "2020-21", 31), ("rate", "2021", "2020-21", 1.7),
            ("rate", "2025", "2024-25", 2.4)})  # fmt: skip
        with self.assertRaises(tidy.ShapeError):
            tidy.validate({"t": {**spec, "section": {}}})

    def test_a_breakdown_may_be_given_by_the_file(self):
        spec = {
            "title": "Care", "about": "Test.", "files": ["fpnc_65", "fpnc_18_64"],
            "area": {"names": ["Local Authority"], "by": "name"},
            "periods_across": {"kind": "financial"},
            "dims": {"age": {"title": "Age", "names": [],
                             "values": {"65 and over": ["65 and over"], "18 to 64": ["18 to 64"]},
                             "files": {"fpnc_65": "65 and over", "fpnc_18_64": "18 to 64"}}},
            "measures": {"value": {"title": "People", "names": []}},
        }  # fmt: skip
        tidy.validate({"t": spec})
        text = b"Local Authority,2024-25,2025-26\nFife,10,20\n"
        found = tidy.read(text, "csv", spec, COUNCILS, "fpnc_18_64").values
        self.assertEqual({(v.period, v.dims["age"], v.value) for v in found},
                         {("2024-25", "18 to 64", 10), ("2025-26", "18 to 64", 20)})  # fmt: skip
        with self.assertRaisesRegex(tidy.ReadError, "no breakdown"):
            tidy.read(text, "csv", spec, COUNCILS, "other")
        bad = {**spec, "dims": {"age": {**spec["dims"]["age"], "files": {"fpnc_65": "x"}}}}
        with self.assertRaises(tidy.ShapeError):
            tidy.validate({"t": bad})

    def test_desnz_figures_are_rounded_to_fit(self):
        from .council_views import decimals

        self.assertEqual(decimals([1060.96, 3]), "#,##0")
        self.assertEqual(decimals([12.5]), "#,##0.0")
        self.assertEqual(decimals([6.59, -2]), "#,##0.##")


class PackTests(SimpleTestCase):
    def test_the_shipped_packs_are_valid(self):
        for source in packs.TABLES:
            for number, content in packs.built_in(source):
                packs.load(content, source, number)

    def test_every_shipped_table_has_a_topic(self):
        from .topics import topic_of

        for source in packs.TABLES:
            for _, content in packs.built_in(source):
                for key in json.loads(content)["tables"]:
                    self.assertTrue(topic_of(f"{source}.{key}"), f"{source}.{key} has no topic")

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

    def test_a_new_version_records_each_figure_it_revised(self):
        self.build()
        self.save(CSV.replace("100,80", "101,80"))
        self.build()
        revision = SourceRevision.objects.get()
        self.assertEqual(
            (revision.area, revision.period, revision.measure, revision.before, revision.after),
            ("Fife", "2013-14", "reviews", 100, 101),
        )
        self.assertEqual(revision.snapshot.source, "test_file")
        self.save(CSV.replace("100,80", "101.004,80"))  # rounding alone isn't a revision
        self.build()
        self.assertEqual(SourceRevision.objects.count(), 1)
        from accounts.models import User

        self.client.force_login(User.objects.create(username="someone"))
        page = self.client.get("/data/revisions/?table=phs.reviews&council=Fife")
        self.assertEqual(page.context["rows"][0]["before"], "100")
        self.assertEqual(page.context["rows"][0]["after"], "101")
        self.assertContains(page, "Fife")
        self.assertContains(self.client.get("/data/"), "1 revised")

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

    def test_a_figure_from_rounded_counts_differs_only_outside_their_range(self):
        home = SourceTable.objects.create(
            source="fpnc", key="fpnc.personal_care_at_home", title="x"
        )
        homes = SourceTable.objects.create(source="fpnc", key="fpnc.care_home_residents", title="x")
        # 600 at home and 400 in care homes, each rounded to 10: 0.6, or 0.5945 to 0.6055.
        for council, lgbf in (("Fife", 0.603), ("Angus", 0.62)):
            for table, value in ((home, 600), (homes, 400)):
                SourceValue.objects.create(table=table, area=council, area_type="council",
                                           period="2024-25", lgbf_year="2024-25", measure="value",
                                           value=value, dims={"age": "65 and over"})  # fmt: skip
            IndicatorValue.objects.create(source_row=1, price_basis="cash", code="SW03a",
                                          local_authority=council, year="2024-25",
                                          family_group="", value=lgbf)  # fmt: skip
        check = rebuilds.run("fpnc")
        self.assertEqual(check.compared, {"SW03a": {"2024-25": 2}})
        self.assertEqual([d["council"] for d in check.differences], ["Angus"])

    def test_a_year_published_in_whole_numbers_allows_their_rounding(self):
        table = SourceTable.objects.create(source="sch", key="sch.exclusions_rate_years", title="x")
        councils = ("Fife", "Angus", "Moray", "Falkirk", "Highland", "Stirling")
        for council in councils:
            SourceValue.objects.create(table=table, area=council, area_type="council",
                                       period="2012-13", lgbf_year="2012-13", measure="value",
                                       value=53.7, dims={})  # fmt: skip
            IndicatorValue.objects.create(source_row=1, price_basis="cash", code="CHN20a",
                                          local_authority=council, year="2012-13",
                                          family_group="", value=54.0)  # fmt: skip
        self.assertEqual(rebuilds.run("sch").differences, [])
        # One figure with a decimal place: the year wasn't published in whole numbers.
        IndicatorValue.objects.filter(local_authority="Fife").update(value=54.1)
        self.assertEqual(len(rebuilds.run("sch").differences), 6)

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

    def test_waste_is_rebuilt_from_sepas_newest_figure_and_older_ones_explain(self):
        def table(key):
            return SourceTable.objects.create(source="sepa", key=key, title="x")

        own, later, revisions = (table("sepa.household"), table("sepa.rate_a_year_later"),
                                 table("sepa.revisions"))  # fmt: skip

        def value(t, area, period, measure, number, **dims):
            SourceValue.objects.create(table=t, area=area, area_type="council", period=period,
                                       lgbf_year=f"{period}-{int(period[2:]) + 1}",
                                       measure=measure, value=number, dims=dims)  # fmt: skip

        def lgbf(area, year, number):
            IndicatorValue.objects.create(source_row=1, price_basis="cash", code="ENV06",
                                          local_authority=area, year=year, family_group="",
                                          value=number)  # fmt: skip

        value(own, "Aberdeen City", "2021", "recycled", 454)
        value(own, "Aberdeen City", "2021", "generated", 1000)
        value(later, "Aberdeen City", "2021", "recycled_percent", 46.79)  # revised a year later
        lgbf("Aberdeen City", "2021-22", 0.468)
        value(revisions, "Angus", "2020", "recycled_percent", 57.9, version="original")
        value(revisions, "Angus", "2020", "recycled", 30231, version="revised")
        value(revisions, "Angus", "2020", "generated", 52167, version="revised")
        lgbf("Angus", "2020-21", 0.579)
        check = rebuilds.run("sepa")
        self.assertEqual(check.compared, {"ENV06": {"2020-21": 1, "2021-22": 1}})
        [angus] = check.differences  # the newest figure, the revised one, is 57.95%
        self.assertEqual(angus["council"], "Angus")
        self.assertIn("as first published", angus["explained"][0]["field"])
        from .mismatches import notes

        self.assertIn("which the LGBF hasn't taken in", notes("ENV06")["Angus", "2020-21"][0])

    def test_population_denominators_by_age(self):
        table = SourceTable.objects.create(source="nrs", key="nrs.population", title="x")
        for age, people in (("All ages", 94040), ("16", 1000), ("64", 900), ("65", 800),
                            ("89", 50), ("90 and over", 40)):  # fmt: skip
            SourceValue.objects.create(table=table, area="Stirling", area_type="council",
                                       period="2025", lgbf_year="2025-26", measure="people",
                                       value=people,
                                       dims={"sex": "Persons", "age": age})  # fmt: skip
        SourceValue.objects.create(table=table, area="Stirling", area_type="council",
                                   period="2025", lgbf_year="2025-26", measure="people",
                                   value=999, dims={"sex": "Males", "age": "16"})  # fmt: skip
        self.assertEqual(rebuilds.people(0)()["Stirling", "2025-26"], 94040)
        self.assertEqual(rebuilds.people(16, 64)()["Stirling", "2025-26"], 1900)
        self.assertEqual(rebuilds.people(75)()["Stirling", "2025-26"], 90)
        IndicatorValue.objects.create(source_row=1, price_basis="cash", code="ECON12a",
                                      local_authority="Stirling", year="2025-26",
                                      family_group="", value=1, denominator=1900)  # fmt: skip
        check = rebuilds.run("nrs")
        self.assertEqual(check.compared["ECON12a"], {"2025-26": 1})
        self.assertEqual(check.differences, [])
        self.assertEqual(tidy.period("1855.0", "calendar"), "1855")  # Scotland's series

    def test_claimants_are_marchs_and_low_pay_a_fraction(self):
        table = SourceTable.objects.create(source="nomis", key="nomis.claimants", title="x")
        for period, year, people in (("2025-02", "2024-25", 1500), ("2025-03", "2024-25", 1440),
                                     ("2025-04", "2025-26", 1400)):  # fmt: skip
            SourceValue.objects.create(table=table, area="Stirling", area_type="council",
                                       period=period, lgbf_year=year, measure="claimants",
                                       value=people,
                                       dims={"sex": "All", "age": "16 and over"})  # fmt: skip
        pay = SourceTable.objects.create(source="ashe", key="ashe.below_living_wage_percent",
                                         title="x")  # fmt: skip
        SourceValue.objects.create(table=pay, area="Stirling", area_type="council", period="2025",
                                   lgbf_year="2024-25", measure="percent", value=14.2,
                                   flag="p")  # fmt: skip
        for code, value, numerator in (("ECON12a", 1, 1440), ("ECON07", 0.142, None)):
            IndicatorValue.objects.create(source_row=1, price_basis="cash", code=code,
                                          local_authority="Stirling", year="2024-25",
                                          family_group="", value=value,
                                          numerator=numerator)  # fmt: skip
        self.assertEqual(rebuilds.run("nomis").differences, [])
        check = rebuilds.run("ashe")
        self.assertEqual((check.compared["ECON07"], check.differences), ({"2024-25": 1}, []))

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

    def test_a_range_of_years_with_a_dash_or_to_is_the_same_title(self):
        from bronze.public import title_words

        self.assertEqual(
            title_words("Charter Data Correction Log 2019-20 - 2024-25"),
            title_words("Charter Data Correction Log 2019-20 to 2024-25"),
        )
        self.assertNotEqual(title_words("Log 2019-20 to 2024-25"), title_words("Log 2019-20"))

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

    def test_a_file_a_year_each_saved_as_its_own(self):
        page = (
            b'<a href="/media/a/2025-household-data-tables.xlsx">'
            b"Household Waste data tables 2025</a>"
            b'<a href="/media/b/2025-commentary.docx">Household Waste commentary 2025</a>'
            b'<a href="/media/c/2019-tables.xlsx">Household Waste data tables 2019</a>'
        )
        item = next(f for f in public.files_of("sepa") if f.key == "sepa_waste")
        seen = []

        def download(url, host, since=""):
            seen.append(url)
            self.assertEqual(host, public.SEPA)
            return (page, "") if url.endswith("/") else (b"PK fake", "")

        with patch.object(public, "download", side_effect=download):
            years = public.years_of(item)
            self.assertEqual([y.key for y in years], ["sepa_waste_2019", "sepa_waste_2025"])
            self.assertEqual(
                years[1].find.address()[0],
                f"https://{public.SEPA}/media/a/2025-household-data-tables.xlsx",
            )
        twice = page + b'<a href="/media/d/other.xlsx">Household Waste data tables 2025</a>'
        with patch.object(public, "download", return_value=(twice, "")):
            with self.assertRaisesRegex(ValueError, "two files"):
                public.years_of(item)
        with patch.object(public, "download", return_value=(b"<p>moved</p>", "")):
            with self.assertRaisesRegex(ValueError, "No links"):
                public.years_of(item)
        away = b'<a href="https://elsewhere.example/x.xlsx">Household Waste data tables 2025</a>'
        with patch.object(public, "download", return_value=(away, "")):
            with self.assertRaisesRegex(ValueError, "another site"):
                public.years_of(item)

    def test_nomis_comes_in_pages_and_only_when_updated(self):
        item = next(f for f in public.files_of("nomis") if f.key == "nomis_claimants")
        header = b'"DATE","GEOGRAPHY_CODE","OBS_VALUE"'
        updated, pages = ["2026-12-15 07:00:00"], []

        def download(url, host, since=""):
            self.assertEqual(host, public.NOMIS)
            if url.endswith(".def.sdmx.json"):
                notes = [{"annotationtitle": "LastUpdated", "annotationtext": updated[0]}]
                family = {"annotations": {"annotation": notes}}
                return json.dumps(
                    {"structure": {"keyfamilies": {"keyfamily": [family]}}}
                ).encode(), ""
            self.assertIn("date=first-latest", url)
            pages.append(url)
            offset = int(url.split("recordoffset=")[1].split("&")[0])
            rows = 2 if offset == 0 else 1
            return header + b"\n" + b"".join(
                b'"2026-11","S12000030",%d\n' % n for n in range(rows)
            ), ""

        with patch.object(public, "download", side_effect=download), \
                patch.object(public.Nomis, "PAGE", 2):  # fmt: skip
            self.assertTrue(public.save(item, timezone.now()))
            self.assertEqual(len(pages), 2)  # the second page was short: the end
            self.assertFalse(public.save(item, timezone.now()))  # not updated: nothing fetched
            self.assertEqual(len(pages), 2)
            updated[0] = "2027-01-19 07:00:00"
            self.assertFalse(public.save(item, timezone.now()))  # updated, but the same rows
            self.assertEqual(len(pages), 4)
        saved = Snapshot.objects.get(source=item.key)
        self.assertEqual(saved.source_modified, "2026-12-15 07:00:00")
        content = save_text(saved)
        self.assertEqual(content.count("DATE"), 1)  # one header for every page
        self.assertEqual(content.count("S12000030"), 3)

        def changing(url, host, since=""):
            if url.endswith(".def.sdmx.json"):
                updated[0] += "!"  # Nomis updated it while the pages came
            return download(url, host, since)

        with patch.object(public, "download", side_effect=changing):
            with self.assertRaisesRegex(ValueError, "while it was fetched"):
                item.find.fetch("")
        with patch.object(public, "download", return_value=(b"<html>busy</html>", "")), \
                patch.object(public.Nomis, "updated", return_value="x"):  # fmt: skip
            with self.assertRaisesRegex(ValueError, "didn't answer with a table"):
                item.find.fetch("")

    def test_govuk_latest_follows_the_collections_latest_release(self):
        item = next(f for f in public.files_of("dwp") if f.key == "dwp_children")
        excel = f"https://{public.GOV_UK_FILES}/media/b/children.ods"
        collection = {
            "details": {"collection_groups": [
                {"title": "Latest release", "documents": ["new"]},
                {"title": "Previous release", "documents": ["old"]}]},
            "links": {"documents": [{"content_id": "new", "base_path": "/government/statistics/n"},
                                    {"content_id": "old",
                                     "base_path": "/government/statistics/o"}]},
        }  # fmt: skip
        page = {"details": {"attachments": [
            {"title": "Children in low income families: local area statistics, financial year "
                      "ending 2025", "url": "/government/statistics/n/html"},
            {"title": "Children in Low Income Families: local area statistics, United Kingdom, "
                      "financial years ending (FYE) 2022 to 2025", "url": excel}]}}  # fmt: skip

        def download(url, host, since=""):
            self.assertEqual(host, public.GOV_UK)
            if url.endswith("/collections/children-in-low-income-families-local-area-statistics"):
                return json.dumps(collection).encode(), ""
            self.assertTrue(url.endswith("/api/content/government/statistics/n"), url)
            return json.dumps(page).encode(), ""

        with patch.object(public, "download", side_effect=download):
            self.assertEqual(item.find.address()[0], excel)
        collection["details"]["collection_groups"][0]["documents"].append("old")
        with patch.object(public, "download", side_effect=download):
            with self.assertRaisesRegex(ValueError, "one latest release"):
                item.find.address()

    def test_a_link_titled_with_its_year_is_the_newest_linked(self):
        item = next(f for f in public.files_of("sds") if f.key == "sds_participation")
        year = timezone.localdate().year
        page = (
            f'<a href="/media/a/{year - 1}.pdf">Annual Participation Measure {year - 1} (Report) '
            "The 12th annual statistical publication</a>"
            f'<a href="/media/b/{year - 1}.xlsx">Annual Participation Measure {year - 1} '
            "(Supplementary Tables) The data contained in this spreadsheet</a>"
            f'<a href="/media/c/{year - 2}.pdf">Annual Participation Measure {year - 2}</a>'
        )

        def download(url, host, since=""):
            self.assertEqual(host, public.SDS)
            return page.encode(), ""

        with patch.object(public, "download", side_effect=download):
            self.assertEqual(item.find.address()[0],
                             f"https://{public.SDS}/media/b/{year - 1}.xlsx")  # fmt: skip
        page = page.replace("Supplementary", "Other")
        with patch.object(public, "download", side_effect=download):
            with self.assertRaisesRegex(ValueError, "0 links"):
                item.find.address()

    def test_a_collection_leads_to_the_newest_years_page_and_its_file(self):
        item = next(f for f in public.files_of("sch") if f.key == "sch_leavers")
        year = timezone.localdate().year
        title = "Summary Statistics for Attainment and Initial Leaver Destinations"
        pages = {
            public.SCHOOLS:
                f'<a href="/publications/no-9/">{title}, No. 9: {year} edition</a>'
                f'<a href="/publications/no-8/">{title}, No. 8: {year - 1} edition</a>',
            "/publications/no-9/documents/": '<a href="/x/report.pdf">Report</a>',
            "/publications/no-8/documents/":
                f'<a href="/x/s.xlsx">SSAILD {year - 1} supplementary tables</a>'
                f'<a href="/x/c.xlsx">SSAILD {year - 1} chart data</a>',
        }  # fmt: skip

        def download(url, host, since=""):
            self.assertEqual(host, public.GOV_SCOT)
            return pages[url.removeprefix(f"https://{public.GOV_SCOT}")].encode(), ""

        with patch.object(public, "download", side_effect=download):
            self.assertEqual(item.find.address()[0], f"https://{public.GOV_SCOT}/x/s.xlsx")
        pages[public.SCHOOLS] += f'<a href="/publications/other/">{title}, {year} edition</a>'
        with patch.object(public, "download", side_effect=download):
            with self.assertRaisesRegex(ValueError, "2 pages"):
                item.find.address()

    def test_each_split_year_linked_from_one_page_is_saved_on_its_own(self):
        item = next(f for f in public.files_of("sch") if f.key == "sch_exclusions")
        page = (
            '<a href="/x/26.xlsx">School exclusions 2025-26</a>'
            '<a href="/x/25.xlsx">School exclusions 2024-25 - Corrected 19th December 2025</a>'
            '<a href="/x/old.xls">School exclusions 2009-10</a>'
            '<a href="/x/report.pdf">School exclusions report</a>'
        )
        with patch.object(public, "download", return_value=(page.encode(), "")):
            found = public.years_of(item)
        self.assertEqual(
            {f.key: f.find.address()[0].rsplit("/", 1)[1] for f in found},
            {"sch_exclusions_2024": "25.xlsx", "sch_exclusions_2025": "26.xlsx"},
        )

    def test_a_file_a_quarter_is_saved_by_the_month_its_quarter_ends(self):
        item = next(f for f in public.files_of("swf") if f.key == "swf")
        listing = (
            '<a href="/publications/a/">Scottish Welfare Fund Statistics: update to 30 June '
            '2026</a><a href="/publications/b/">Scottish Welfare Fund Statistics: annual update '
            "2023-24</a>"
            '<a href="/publications/c/">Scottish Welfare Fund: data monitoring guidance</a>'
        )
        pages = {
            "/publications/a/documents/": '<a href="/f/a.xlsx">SWF Tables - April 2022 to June '
            '2026</a><a href="/f/a.docx">SWF data</a>',
            "/publications/b/documents/": '<a href="/f/b.xlsm">SWF Tables to March 2024</a>',
        }  # fmt: skip
        opened = []

        def download(url, host, since=""):
            path = url.removeprefix(f"https://{public.GOV_SCOT}")
            opened.append(path)
            return (pages.get(path) or listing).encode(), ""

        with patch.object(public, "download", side_effect=download):
            found = public.years_of(item)
        self.assertEqual({f.key: f.find.address()[0].rsplit("/", 1)[1] for f in found},
                         {"swf_202606": "a.xlsx", "swf_202403": "b.xlsm"})  # fmt: skip
        housing = next(f for f in public.files_of("swf") if f.key == "dhp").find
        self.assertEqual(
            housing.quarter(
                "Discretionary Housing Payments in Scotland: 1 April 2024 to 31 March 2025"
            ),
            "202503",
        )
        self.assertEqual(
            housing.quarter(
                "Discretionary Housing Payments in Scotland: 1 April 2024 to 30 September2024"
            ),
            "",
        )

    def test_a_calendar_quarter_release_is_saved_by_its_last_month(self):
        staff = next(f for f in public.files_of("pse") if f.key == "pse").find
        page = "Public sector employment in Scotland: employment by organisation for "
        self.assertEqual(staff.quarter(page + "2nd Quarter 2026"), "202606")
        self.assertEqual(staff.quarter(page + "1st Quarter 2026"), "202603")
        self.assertEqual(staff.quarter(page + "5th Quarter 2026"), "")

    def test_split_years_each_on_their_own_page(self):
        item = next(f for f in public.files_of("csw") if f.key == "csw_protection")
        title = "Children's Social Work Statistics 2024-25 - Child Protection - Additional Tables"
        pages = {
            public.SOCIAL_WORK.format(part="child-protection-2024-25"):
                f'<a href="/binaries/a.xlsx">{title} (XLSX, 1 MB)</a>',
            public.SOCIAL_WORK.format(part="child-protection-2023-24"):
                '<a href="/binaries/b.xlsx">Child Protection Statistics 2023-24 - Additional '
                "Tables</a>",
        }  # fmt: skip

        def download(url, host, since=""):
            path = url.removeprefix(f"https://{public.GOV_SCOT}")
            if path in pages:
                return pages[path].encode(), ""
            raise urllib.error.HTTPError(url, 404, "Not found", {}, None)

        with patch.object(public, "download", side_effect=download):
            found = {i.key: i.find.address()[0] for i in public.years_of(item)}
        self.assertEqual(found, {
            "csw_protection_2023": f"https://{public.GOV_SCOT}/binaries/b.xlsx",
            "csw_protection_2024": f"https://{public.GOV_SCOT}/binaries/a.xlsx",
        })  # fmt: skip

    def test_each_year_on_its_own_page_and_earlier_ones_elsewhere(self):
        item = next(f for f in public.files_of("ofcom") if f.key == "ofcom_mobile")
        year = timezone.now().year
        pages = {
            public.OLD_DATA: '<a href="/a/m22.zip?v=1">Mobile coverage local and unitary '
                             "authority data (ZIP, 78.3 KB)</a>",
            public.DATA_2023: '<a href="/a/m23.zip?v=2">Mobile coverage local and unitary '
                              'authority data (ZIP, 85 KB)</a><a href="/a/m23g.zip">Mobile '
                              "coverage local and unitary authority data with 5g (ZIP)</a>",
            public.CONNECTED.format(year=2025): '<a href="/a/m25.zip">Mobile coverage</a>'
                                                '<a href="/a/about.pdf">About this data: Mobile'
                                                " coverage</a>",
        }  # fmt: skip

        def download(url, host, since=""):
            self.assertEqual(host, public.OFCOM)
            path = url.removeprefix(f"https://{public.OFCOM}")
            if path in pages:
                return pages[path].encode(), ""
            raise urllib.error.HTTPError(url, 404, "Not found", {}, None)

        with patch.object(public, "download", side_effect=download):
            found = {i.key: i.find.address()[0] for i in public.years_of(item)}
        self.assertEqual(found, {
            "ofcom_mobile_2022": f"https://{public.OFCOM}/a/m22.zip?v=1",
            "ofcom_mobile_2023": f"https://{public.OFCOM}/a/m23.zip?v=2",
            "ofcom_mobile_2025": f"https://{public.OFCOM}/a/m25.zip",
        })  # fmt: skip
        self.assertGreaterEqual(year, 2025)
        pages[public.CONNECTED.format(year=2025)] += '<a href="/a/x.zip">Mobile coverage map</a>'
        with patch.object(public, "download", side_effect=download):
            with self.assertRaisesRegex(ValueError, "2 links"):
                item.find.addresses()

    def test_govuk_finds_the_newest_page_and_its_file_by_title(self):
        item = next(f for f in public.files_of("desnz") if f.key == "desnz_emissions")
        year = timezone.now().year
        excel = f"https://{public.GOV_UK_FILES}/media/a1/tables.xlsx"

        def download(url, host, since=""):
            self.assertEqual(host, public.GOV_UK)
            self.assertIn("/api/content/government/statistics/", url)
            if url.endswith(f"2005-to-{year - 1}"):
                files = [
                    {"title": f"2005 to {year - 1} UK local and regional greenhouse gas "
                              "emissions – data tables (Excel)", "url": excel},
                    {"title": f"2005 to {year - 1} UK local and regional greenhouse gas "
                              "emissions: statistical release (PDF)", "url": excel + ".pdf"},
                ]  # fmt: skip
                return json.dumps({"details": {"attachments": files}}).encode(), ""
            raise urllib.error.HTTPError(url, 404, "Not found", {}, None)

        with patch.object(public, "download", side_effect=download):
            self.assertEqual(item.find.address()[0], excel)

        def elsewhere(url, host, since=""):
            files = [
                {
                    "title": f"2005 to {year} UK local and regional greenhouse gas emissions "
                    "data tables (Excel)",
                    "url": "https://example.org/t.xlsx",
                }
            ]
            return json.dumps({"details": {"attachments": files}}).encode(), ""

        with patch.object(public, "download", side_effect=elsewhere):
            with self.assertRaisesRegex(ValueError, "another site"):
                item.find.address()

    def test_the_newest_years_tables_passing_over_a_report_only_year(self):
        item = next(f for f in public.files_of("ashe") if f.key == "ashe_tables")
        year = timezone.now().year
        seen = []

        def download(url, host, since=""):
            self.assertEqual(host, public.GOV_SCOT)
            seen.append(url)
            if f"earnings-{year}/" in url:
                return (
                    b'<a href="/binaries/report.pdf">Annual survey of hours and earnings: x</a>',
                    "",
                )
            if f"earnings-{year - 1}/" in url:
                return (
                    f'<a href="/binaries/t.xlsx">Annual Survey of Hours and Earnings: {year - 1}'
                    " - Supporting Tables</a>"
                ).encode(), ""
            raise AssertionError(url)

        with patch.object(public, "download", side_effect=download):
            self.assertEqual(item.find.address()[0], f"https://{public.GOV_SCOT}/binaries/t.xlsx")
        self.assertEqual(len(seen), 2)

        def missing(url, host, since=""):
            raise urllib.error.HTTPError(url, 404, "Not found", {}, None)

        with patch.object(public, "download", side_effect=missing):
            with self.assertRaisesRegex(ValueError, "No page of the last"):
                item.find.address()

    def test_each_years_download_by_its_label(self):
        item = (
            '<div class="download__item"><div class="download__item-details-label">Fife Council '
            "Climate Change Report {label}</div><span>(XLSX, 6 MB)</span>"
            "<a href='https://{host}/wp-content/uploads/{name}'>Download</a></div>"
        )
        page = "".join(
            item.format(label=label, name=name, host=public.SSN)
            for label, name in (("2024-25", "PBCCD-2025.xlsx"), ("pilot year 2014-15", "a.xlsx"),
                                ("2015-16", "b.pdf"))
        ).encode()  # fmt: skip
        find = public.Downloads(public.SSN, "/organisation-report/fife-council/")
        with patch.object(public, "download", return_value=(page, "")):
            found = find.addresses()
        self.assertEqual(sorted(found), ["2014", "2024"])  # by the label, never the file's name
        self.assertTrue(found["2024"].endswith("PBCCD-2025.xlsx"))
        twice = page + item.format(label="2024-25", name="c.xlsx", host=public.SSN).encode()
        elsewhere = item.format(label="2024-25", name="c.xlsx", host="elsewhere.example").encode()
        for wrong in (twice, elsewhere):
            with patch.object(public, "download", return_value=(wrong, "")):
                with self.assertRaises(ValueError):
                    find.addresses()
        self.assertEqual(len(public.files_of("ccr")), 32)

    def test_a_fixed_address_can_name_its_file(self):
        item = next(f for f in public.files_of("sepa") if f.key == "sepa_materials")
        with patch.object(public, "download", return_value=(b"GeographyCode,DateCode\n", "")):
            self.assertTrue(public.save(item, timezone.now()))
        self.assertEqual(Snapshot.objects.get(source="sepa_materials").encoding, "csv")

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


def save_text(snapshot) -> str:
    return gzip.decompress(snapshot.original.content).decode()


class CareInspectorateTests(SimpleTestCase):
    """Engine 12, as the Care Inspectorate's pack uses it."""

    def test_columns_renamed_each_year_months_and_the_newest_files_month(self):
        pack = json.loads(Path(settings.BASE_DIR, "packs/ci/1.json").read_text())
        tidy.validate(pack["tables"])
        services = pack["tables"]["services"]
        header = (
            "CSNumber,CareService,ServiceName,Manager_Name,Council_Area_Name,MinGrade,"
            "Complaints_upheld_2627,Dec25_Annual_Return_Submitted,first_date_2627"
        )
        content = (
            f"{header}\r\nCS2010000001,Child Minding,Jo Bloggs,Jo Bloggs,Fife,5,0,Yes,\r\n"
            "CS2003000002,Care Home Service,Hill,A Manager,outside Scotland,,1,No,\r\n"
        )
        reading = tidy.read(content.encode(), "csv", services, pack["councils"],
                            "ci_datastore_202611")  # fmt: skip
        self.assertEqual(reading.unknown_columns, [])  # Complaints_upheld_{year} and so on
        lowest = [v for v in reading.values if v.measure == "lowest"]
        self.assertEqual([(v.area, v.period, v.value) for v in lowest], [("Fife", "2026-11", 5.0)])
        self.assertEqual(lowest[0].dims["service"], "CS2010000001")
        texts = " ".join(str(v.dims) + v.text for v in reading.values)
        self.assertNotIn("Bloggs", texts)  # names are never read
        self.assertNotIn("Complaints_upheld_2627", json.dumps(pack))
        march = pack["tables"]["march"]["family"]
        self.assertTrue(tidy.in_range("202603", march))
        self.assertFalse(tidy.in_range("202611", march))
        self.assertFalse(tidy.in_range("201903", march))  # before its `from`

    def test_a_newer_engine_alone_rebuilds_nothing(self):
        pack = json.loads(Path(settings.BASE_DIR, "packs/ccr/1.json").read_text())
        before = datasets.rules_hash(pack, "footprint")
        with patch.object(packs, "ENGINE", packs.ENGINE + 1):
            self.assertEqual(datasets.rules_hash(pack, "footprint"), before)
        self.assertNotEqual(datasets.rules_hash({**pack, "engine": 13}, "footprint"), before)
