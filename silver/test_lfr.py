"""The LFR reader and its rules, with small workbooks laid out like the real forms."""

import copy
import gzip
import io
import json

import openpyxl
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from bronze.models import OriginalFile, Snapshot

from . import lfr, packs
from .lfr_sheet import figures, plain

PACK = json.loads(packs.built_in("lfr")[0][1])  # the newest
FIFE = {"Fife": []}


def roads(year="2024-25", support="Support Services", lighting="Lighting"):
    """A cut-down roads form: headings over three rows, and stray checks beside it."""
    return [
        [None, "LFR 05: Roads & Transport"],
        [None, year],
        [None, "Fife", "Failed validation checks:", None, 0, "Complete?"],
        [None, "Income as a negative", None, None, None, None, None, "£ thousands"],
        [None, None, "Roads", None, None, None, None, "Parking Services", "Control\nTotal"],
        [None, None, "Construction", "Maintenance", None, None, lighting, None, None],
        [None, None, None, "Winter Maintenance", "Other", "Total Maintenance"],
        [None, "Expenditure"],
        [None, support, 1, 2, 3, 5, 4, 7, 99],
        [None, "Third Party Payments: To RTPs and VJBs – Councils only"],
        [None, "All other expenditure", 10, 20, 30, 50, 40, 70, 99],
        [None, f"Gross Expenditure on a funding basis: {year}", 11, 22, 33, 55, 44, 77, 99],
        [],
        [None, "Income"],
        [None, "All other income", 0, 0, -3, -3, -4, -90, 99],
        [None, "Gross Income on a funding basis", 0, 0, -3, -3, -4, -90, 99],
        [None, "Net Revenue Expenditure on a funding basis", 11, 22, 30, 52, 40, -13, 99],
        [None, "Validation checks: Please check and provide a comment"],
        [None, "Gross Expenditure on a funding basis: 2023-24", 9, 9, 9, 18, 9, 9, None],
    ]


def capital(typed="Community hubs", amount=0):
    return [
        [None, "PART A: Summary"],
        [None, "Item", None, "General Fund", "HRA"],
        [None, 1, "Roads", 999, 999],
        [None, "PART D: Service Breakdown"],
        [None, None, None, "Tangible Fixed Assets", None, "Intangible Assets"],
        [None, None, None, "Acquisition of Land, Existing Buildings or Works",
         "Vehicles, Plant, Machinery & Equipment"],
        [None, "Item", None, "£000s", "£000s", "£000s"],
        [None, "Roads and Transport"],
        [None, 111, "Roads", 1, 2, 3],
        [None, "148a", typed, amount, 0, 0],
        [None, "PART E: Financing"],
        [None, 200, "Roads", 888, 888, 888],
    ]  # fmt: skip


GROSS = "Gross Expenditure by Service Type (include contributions from other Local Authorities)"
OLD_GROSS = "Services by Client Group - Gross Expenditure (please break Row 16 down by service)"
OLDER = "Older Persons (aged over 65)"


def social(year="2024-25", check=None):
    """Social work's form: from 2021-22 the same sub-headings repeat under each main heading."""
    if year < "2019-20":
        return [
            [None, "LFR 03: Social Work"],
            [None, "£ thousands", OLDER, "Children with a Disability", "Total Social Work"],
            [None, OLD_GROSS],
            [None, "Care Homes", 30, 4, 30, check],
            [None, "Accommodation-based Services", 30, 0, 30, check],
        ]
    return [
        [None, "LFR 03: Social Work"],
        [None, "£ thousands", "Adult Social Care", "Total Social Work"],
        [None, GROSS],
        [None, "Accommodation-based Services"],
        [None, "Secure Accommodation", 5, 5],
        [None, "Total Accommodation-based Services", 5, 5],
        [None, "Customer and Client Receipts by Service Type"],
        [None, "Accommodation-based Services"],
        [None, "Secure Accommodation", -2, -2],
        [None, "Total Accommodation-based Services", -2, -2],
    ]


def book(sheets: dict) -> bytes:
    made = openpyxl.Workbook()
    made.remove(made.active)
    for name, rows in sheets.items():
        sheet = made.create_sheet(name)
        for row in rows:
            sheet.append(row)
    file = io.BytesIO()
    made.save(file)
    return file.getvalue()


def read(rows, code="05", year="2024-25", pack=PACK):
    reading = lfr.Reading()
    lfr.read_sheet(rows, "Fife", lfr.Rules(pack, code), year, reading)
    return reading


def values(reading):
    return {key[1:]: amount.value for key, amount in reading.amounts.items()}


class SheetTests(SimpleTestCase):
    def test_headings_cover_the_columns_after_them_and_no_further(self):
        found = {f.service for f in figures(roads()) if f.line == "Support Services"}
        self.assertEqual(
            found,
            {
                ("Roads", "Construction"),
                ("Roads", "Maintenance", "Winter Maintenance"),
                ("Roads", "Maintenance", "Other"),
                ("Roads", "Maintenance", "Total Maintenance"),
                ("Roads", "Lighting"),
                ("Parking Services",),
                ("Control Total",),
            },
        )

    def test_names_compare_by_their_words(self):
        for a, b in (
            ("Roads & Transport", "Roads and Transport"),
            ("Gross Expenditure: 2023-24", "gross  expenditure:"),
            ("Authority's Accounts", "Authoritys accounts"),
        ):
            self.assertEqual(plain(a), plain(b))
        self.assertNotEqual(plain("Other Income"), plain("All other income"))


class EngineFourTests(SimpleTestCase):
    """What the reader learned for the returns no LGBF cost uses."""

    def test_a_row_of_na_is_no_heading(self):
        rows = [
            [None, None, "Finance", "Legal"],
            [None, "All other expenditure", 5, 6],
            [None, "Validation checks"],
            [None, "Net expenditure: 2016-17", "n/a", "n/a"],
            [None, "Additional information"],
            [None, "Employee costs", 3, 4],
        ]
        found = {(f.line, f.service) for f in figures(rows) if isinstance(f.value, int)}
        self.assertIn(("Employee costs", ("Finance",)), found)
        self.assertIn(("Employee costs", ("Legal",)), found)

    def test_a_column_headed_only_by_its_unit(self):
        rows = [
            [None, None, "£ thousands", None, "Control Total", "Difference"],
            [None, "Discounts", 22077],
            [None, "Exemptions", 11038],
            [None, "Net income", -194348, None, -194348, 0],
        ]
        self.assertNotIn("Discounts", [f.line for f in figures(rows)])
        found = {(f.line, f.service, f.value) for f in figures(rows, units=True)}
        self.assertIn(("Discounts", ("£ thousands",), 22077), found)
        self.assertIn(("Net income", ("Control Total",), -194348), found)
        self.assertEqual(plain("£ thousands"), "thousands")

    def test_a_heading_with_the_same_name_as_its_total(self):
        rows = [
            [None, None, "General Fund", "HRA"],
            [None, "MOVEMENT IN RESERVES"],
            [None, "Other transfers", 1, 2],
            [None, "Movement in Reserves", 1, 2],
        ]
        spec = {
            "title": "Reserves", "across": "services", "common": False,
            "services": {"gf": {"title": "GF", "names": ["general fund"]},
                         "hra": {"title": "HRA", "names": ["hra"]}},
            "lines": {"other": {"title": "Other",
                                "names": ["movement in reserves > other transfers"]},
                      "movement": {"title": "Movement",
                                   "names": ["movement in reserves > movement in reserves"]}},
            "ignore": {"services": [], "lines": []},
        }  # fmt: skip
        pack = {"lines": {}, "sections": [], "last_year": [], "adjustments": [],
                "returns": {"23": spec}}  # fmt: skip
        reading = lfr.Reading()
        lfr.read_sheet(rows, "Fife", lfr.Rules(pack, "23"), "2024-25", reading)
        self.assertIn(("lines", "other transfers"), reading.unknown)
        spec["headings"] = ["movement in reserves"]
        reading = lfr.Reading()
        lfr.read_sheet(rows, "Fife", lfr.Rules(pack, "23"), "2024-25", reading)
        self.assertEqual(dict(reading.unknown), {})
        self.assertEqual(reading.amounts["Fife", "hra", "other"].value, 2)


class BodyTests(SimpleTestCase):
    """Pension funds: sheets for bodies, not councils (engine 4)."""

    spec = {
        "title": "Pension funds", "across": "services", "common": False,
        "bodies": {"Fife Pension Fund": ["fife pf", "fife"], "Two funds": ["aberdeen city"],
                   "Fund A": ["fund a"], "Fund B": ["fund b"]},
        "within": {"Two funds": ["Fund A", "Fund B"]},
        "services": {"total": {"title": "Total", "names": ["total"]},
                     "fte": {"title": "Staff", "names": ["fte"], "unit": "count"}},
        "lines": {"paid": {"title": "Paid", "names": ["paid"]}},
        "ignore": {"services": [], "lines": []},
    }  # fmt: skip

    def pack(self):
        return {"lines": {}, "sections": [], "last_year": [], "adjustments": [],
                "councils": ["Fife"], "returns": {"24": copy.deepcopy(self.spec)}}  # fmt: skip

    def book(self, sheets):
        book = openpyxl.Workbook()
        book.remove(book.active)
        for title, value in sheets.items():
            sheet = book.create_sheet(title)
            for row in ([None, None, "Total", "FTE"], [None, "Paid", value, 2]):
                sheet.append(row)
        out = io.BytesIO()
        book.save(out)
        return out.getvalue()

    def test_sheets_are_read_by_body(self):
        content = self.book({"Scotland": 10, "Fife PF": 10})
        reading = lfr.read(content, "24", "2024-25", self.pack(), lambda name: "")
        self.assertEqual(reading.problems, [])
        self.assertEqual(reading.amounts["Fife Pension Fund", "total", "paid"].value, 10)
        self.assertEqual(lfr.unit(lfr.Rules(self.pack(), "24"), "fte", "paid"), "count")
        self.assertEqual(lfr.check(reading, self.pack(), "24"), [])

    def test_a_sheet_that_covers_others_is_not_counted_twice(self):
        content = self.book({"Scotland": 10, "Aberdeen City": 10, "Fund A": 4, "Fund B": 6})
        reading = lfr.read(content, "24", "2017-18", self.pack(), lambda name: "")
        self.assertEqual(lfr.check(reading, self.pack(), "24"), [])
        content = self.book({"Scotland": 10, "Aberdeen City": 10})
        reading = lfr.read(content, "24", "2018-19", self.pack(), lambda name: "")
        self.assertEqual(lfr.check(reading, self.pack(), "24"), [])


class RepeatedHeadingTests(SimpleTestCase):
    """The statutory accounts repeat their column headings above each block (2017-18, 2018-19)."""

    rows = [
        [None, None, "Statutory Accounts", None, None, "Funding Basis"],
        [None, "Income and expenditure", "General Fund", "Total", None, "General Fund", "Total"],
        [None, "Gross expenditure", 10, 10, None, 8, 8],
        [None, "Movement in reserves", None, "Analysis"],
        [None, None, "General Fund", "Total", None, "General Fund", "Total"],
        [None, "Capital funded from revenue", 1, 1, None, 2, 2],
        [None, "Capital funded from revenue", 1, 1, None, 2, 9],
    ]

    def test_a_repeated_heading_keeps_the_wider_one(self):
        found = {}
        for f in figures(self.rows, repeats=True):
            found.setdefault((f.section, f.line, f.service), f.value)
        self.assertEqual(found["", "Gross expenditure", ("Funding Basis", "General Fund")], 8)
        key = ("Movement in reserves", "Capital funded from revenue", ("Funding Basis", "Total"))
        self.assertEqual(found[key], 2)
        plain_found = {(f.line, f.service) for f in figures(self.rows)}
        self.assertIn(("Capital funded from revenue", ("General Fund",)), plain_found)

    def test_a_subtotal_of_one_line_is_skipped(self):
        groups = {"statutory accounts": "accounts", "funding basis": "funding"}
        services = {
            f"{short}.{part}": {"title": short, "names": [f"{group} > {part.replace('_', ' ')}"]}
            for group, short in groups.items()
            for part in ("general_fund", "total")
        }
        spec = {
            "title": "Accounts", "across": "services", "common": False, "repeats": True,
            "services": services,
            "lines": {"gross": {"title": "Gross", "names": ["gross expenditure"]},
                      "capital": {"title": "Capital",
                                  "names": ["movement in reserves > capital funded from revenue"]}},
            "ignore": {"services": [], "lines": []},
        }  # fmt: skip
        pack = {"lines": {}, "sections": [], "last_year": [], "adjustments": [],
                "returns": {"a0": spec}}  # fmt: skip
        reading = lfr.Reading()
        lfr.read_sheet(self.rows, "Fife", lfr.Rules(pack, "a0"), "2017-18", reading)
        self.assertEqual(len(reading.problems), 1)
        spec["subtotals"] = ["movement in reserves > capital funded from revenue"]
        reading = lfr.Reading()
        lfr.read_sheet(self.rows, "Fife", lfr.Rules(pack, "a0"), "2017-18", reading)
        self.assertEqual(reading.problems, [])
        self.assertEqual(reading.amounts["Fife", "funding.total", "capital"].value, 2)


class ReadTests(SimpleTestCase):
    def test_reads_figures_by_service_and_line(self):
        reading = read(roads())
        got = values(reading)
        self.assertEqual(got["roads.other", "support"], 3)
        self.assertEqual(got["roads.lighting", "gross"], 44)
        self.assertEqual(got["parking", "other_income"], -90)
        self.assertEqual(reading.last_year["Fife", "roads.lighting", "gross"], 9)
        self.assertFalse(reading.unknown or reading.problems)

    def test_moved_rows_and_columns_read_the_same(self):
        before = values(read(roads()))
        moved = [[], [], *[[None, *row] for row in roads()]]
        moved.insert(10, [None, None, "Third Party Payments to Joint Boards - Requisitions Only"])
        self.assertEqual(values(read(moved)), before)

    def test_swapped_services_follow_their_headings(self):
        rows = roads()
        for row in rows[4:]:
            row += [None] * (9 - len(row))
            row[2], row[6] = row[6], row[2]
        rows[4][2], rows[4][6] = "Roads", None
        self.assertEqual(values(read(rows))["roads.lighting", "support"], 4)

    def test_an_unknown_name_is_reported_and_left_out(self):
        reading = read(roads(support="Corporate Overheads", lighting="Street Lamps"))
        self.assertIn(("lines", "expenditure > corporate overheads"), reading.unknown)
        self.assertIn(("services", "roads > street lamps"), reading.unknown)
        self.assertNotIn(("roads.construction", "support"), values(reading))
        self.assertNotIn(("roads.lighting", "gross"), values(reading))

    def test_capital_reads_only_its_part_with_services_down_the_side(self):
        reading = read(capital(), "cr")
        self.assertEqual(
            values(reading),
            {("roads", "land"): 1, ("roads", "vehicles"): 2, ("roads", "intangible"): 3},
        )
        self.assertFalse(reading.unknown)

    def test_a_typed_note_is_reported_only_if_it_has_a_figure(self):
        self.assertFalse(read(capital("Community hubs", 0), "cr").unknown)
        self.assertTrue(read(capital("Community hubs", 5), "cr").unknown)

    def test_parts_are_added_up_only_when_the_whole_was_not_asked_for(self):
        rows = capital()
        rows[7:10] = [
            [None, "Social Work"],
            [None, 1, "Older People", 5, 0, 0],
            [None, 2, "Other Adults Services", 7, 0, 0],
        ]
        self.assertEqual(values(read(rows, "cr"))["social_work.adults", "land"], 12)
        rows.insert(8, [None, 3, "Adult Social Care", 20, 0, 0])
        self.assertEqual(values(read(rows, "cr"))["social_work.adults", "land"], 20)

    def test_parts_are_not_added_up_when_one_may_have_a_new_name(self):
        rows = capital()
        rows[7:10] = [
            [None, "Social Work"],
            [None, 1, "Older People", 5, 0, 0],
            [None, 2, "Adults of working age", 7, 0, 0],
        ]
        content = book({"Fife": rows})
        pack = {**PACK, "councils": FIFE}
        found = values(lfr.read(content, "cr", "2024-25", pack, lambda name: name))
        self.assertNotIn(("social_work.adults", "land"), found)
        self.assertIn(5, found.values())

    def test_older_years_are_made_comparable_as_the_government_says(self):
        rows = roads("2018-19")
        rows.insert(9, [None, "Contributions to Integration Joint Boards", 6, 0, 0, 0, 0, 0, 0])
        old = read(rows, year="2018-19").amounts["Fife", "roads.construction", "gross"]
        self.assertEqual((old.value, old.comparable), (11, 5))
        now = read(rows, year="2024-25").amounts["Fife", "roads.construction", "gross"]
        self.assertEqual((now.value, now.comparable), (11, 11))

    def test_the_same_line_under_two_main_headings_is_kept_apart(self):
        reading = read(social(), "03")
        got = values(reading)
        self.assertEqual(got["social_work.adults", "secure"], 5)
        self.assertEqual(got["social_work.adults", "charges_secure"], -2)
        self.assertFalse(reading.unknown or reading.problems)

    def test_older_client_groups_add_up_to_adult_social_care(self):
        reading = read(social("2018-19"), "03", "2018-19")
        self.assertEqual(values(reading)["social_work.adults", "care_homes"], 30)
        # The side column's total is blank in many councils, and in no other total.
        self.assertEqual(lfr.check(reading, PACK, "03", "2018-19"), [])

    def test_a_check_beside_the_last_column_is_not_a_second_figure(self):
        reading = read(social("2018-19", check=0), "03", "2018-19")
        self.assertEqual(reading.problems, [])
        self.assertEqual(values(reading)["social_work", "care_homes"], 30)

    def test_income_from_joint_boards_counts_in_full_in_older_years(self):
        rows = roads("2018-19")
        amounts = [6, 0, 0, 0, 0, 0, 0]
        income = [None, None, "Income"]
        extra = [
            [None, "Contributions from Integration Joint Boards", *[-x for x in amounts]],
            [None, "Net Contributions from Integration Joint Boards", *[-x // 3 for x in amounts]],
            [None, "Gross Income adjusted for LFR Purposes", -10, 0, 0, 0, 0, 0, 0],
        ]
        found = read([*rows, income[:1] + ["Income"], *extra], year="2018-19").amounts
        amount = found["Fife", "roads.construction", "income_adjusted"]
        self.assertEqual((amount.value, amount.comparable), (-10, -10 + 2 - 6))

    def test_totals_keep_the_payments_to_joint_boards(self):
        """They're counted in social work's total now, but in none of its services."""
        change = next(
            item for item in PACK["adjustments"]
            if item["line"] == "gross_adjusted" and "services" in item
        )  # fmt: skip
        self.assertEqual(set(change["add"]), {"gross_adjusted", "gross", "from_councils"})
        values = {
            ("social_work", "gross_adjusted"): lfr.Amount(318, 318, 1, 1),
            ("social_work", "gross"): lfr.Amount(464, 464, 1, 1),
            ("social_work", "from_councils"): lfr.Amount(-1, -1, 1, 1),
        }
        lfr.adjust(values, PACK, "2017-18")
        self.assertEqual(values["social_work", "gross_adjusted"].comparable, 463)

    def test_a_known_difference_is_found_again_if_it_changes(self):
        rows = roads()
        rows[10][3] = 60
        found = lfr.check(read(rows), PACK, "05", "2024-25")
        pack = copy.deepcopy(PACK)
        pack["returns"]["05"]["known_differences"] = {"2024-25": found}
        packs.validate(pack)
        self.assertEqual(lfr.check(read(rows), pack, "05", "2024-25"), [])
        rows[10][3] = 61
        self.assertTrue(lfr.check(read(rows), pack, "05", "2024-25"))

    def test_two_different_figures_for_one_thing_are_a_problem(self):
        rows = roads()
        rows.insert(9, [None, "Support services", 50, 2, 3, 5, 4, 7, 99])
        self.assertIn("two figures for roads.construction, support", read(rows).problems[0])

    def test_the_check_finds_a_figure_that_does_not_add_up(self):
        self.assertEqual(lfr.check(read(roads()), PACK, "05"), [])
        rows = roads()
        rows[10][3] = 60  # one spending figure, 40 too many
        self.assertTrue(lfr.check(read(rows), PACK, "05"))

    def test_the_check_compares_councils_with_their_total(self):
        pack = {**PACK, "councils": FIFE}
        total = [[cell * 2 if isinstance(cell, int) else cell for cell in r] for r in roads()]
        for sheet, faults in ((roads(), 0), (total, 1)):
            content = book({"Notes": [["x"]], "Councils": sheet, "Fife": roads()})
            reading = lfr.read(content, "05", "2024-25", pack, lambda n: n if n in FIFE else "")
            self.assertEqual(bool(lfr.check(reading, pack, "05")), bool(faults))

    def test_a_missing_council_or_an_empty_sheet_is_a_problem(self):
        pack = {**PACK, "councils": {"Fife": [], "Moray": []}}
        content = book({"Fife": [["nothing"]]})
        reading = lfr.read(content, "05", "2024-25", pack, lambda n: n)
        self.assertEqual(reading.problems, ["No figures found for Fife", "No sheet for Moray"])


class PackTests(TestCase):
    def test_every_break_and_adjustment_says_why(self):
        packs.validate(PACK)
        self.assertTrue(all(item["why"] for item in PACK["breaks"] + PACK["adjustments"]))

    def test_refuses_anything_but_the_allowed_shape(self):
        def changed(change):
            pack = copy.deepcopy(PACK)
            change(pack)
            return pack

        for change in (
            lambda p: p.update(code="print()"),
            lambda p: p["lines"]["gross"].update(formula="=1+1"),
            lambda p: p["lines"]["gross"]["names"].append("SELECT * FROM x;"),
            lambda p: p["lines"]["gross"].update(total_of=["nothing"]),
            lambda p: p["lines"]["gross"].update(unit="euros"),
            lambda p: p["lines"]["net"]["names"].append("support services"),
            lambda p: p["returns"]["05"].update(across="sideways"),
            lambda p: p["adjustments"][0]["add"].update(gross=5),
            lambda p: p["breaks"][0].update(line="nothing"),
            lambda p: p.update(returns=[]),
            lambda p: p["adjustments"][0].update(services=["nothing"]),
            lambda p: p["returns"]["03"].update(subheadings=["<b>"]),
            lambda p: p["returns"]["03"].update(known_differences={"2018": ["x"]}),
        ):
            with self.assertRaises(packs.PackError):
                packs.validate(changed(change))

    def save(self, content):
        snapshot = Snapshot.objects.create(
            source="lfr_2024-25_05", ingested_at=timezone.now(), url="https://x", sha256="1",
            size=1, encoding="xlsx", columns=[], row_count=0,
        )  # fmt: skip
        OriginalFile.objects.create(snapshot=snapshot, content=gzip.compress(content))

    def test_a_pack_that_cannot_read_a_saved_workbook_is_refused(self):
        pack = {**PACK, "councils": FIFE}
        self.save(book({"Fife": roads()}))
        self.assertEqual(packs.try_pack(pack), ("", []))
        self.save(book({"Moray": roads()}))
        self.assertEqual(packs.try_pack(pack), ("No sheet for Fife", []))

    def test_a_new_install_starts_with_the_newest_pack(self):
        self.assertEqual(packs.active_pack("lfr").number, packs.built_in("lfr")[0][0])
