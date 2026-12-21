import csv
import io
import unittest
from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from accounts.testing import SignedIn
from bronze.sources import SOURCES
from bronze.tests import run
from silver import build as build_module
from silver import checks

from .amendments import check_corrections, same
from .automap import normalise
from .build import build_stale
from .mappings import IGNORE, MAPPINGS
from .models import Build, CalculatedColumns, IndicatorValue, MappingChoice

REAL = MAPPINGS[0]
COLUMNS = [column.names[0] for column in REAL.columns]
ROW = ["C&L01", "Angus", "2010-11", "Rural", *[str(n) for n in range(1, 10)]]


def publish(columns=COLUMNS, *rows):
    out = io.StringIO()
    csv.writer(out).writerows([columns, *(rows or [ROW])])
    run(out.getvalue().encode())
    with patch.object(build_module, "logger"):
        return build_stale()


def unchecked():
    return patch.object(build_module, "check", return_value=checks.Findings())


def without(name):
    position = COLUMNS.index(name)
    drop = lambda items: items[:position] + items[position + 1 :]  # noqa: E731
    return drop(COLUMNS), drop(ROW)


def setUpModule():
    # These files have one or two councils. ChecksTests covers the expected 32.
    for name, value in (("expected_councils", frozenset()), ("expected_indicators", 0)):
        patcher = patch.object(checks, name, return_value=value)
        patcher.start()
        unittest.addModuleCleanup(patcher.stop)


class MappingTests(TestCase):
    def test_names_lead_to_one_place_and_targets_exist(self):
        for mapping in MAPPINGS:
            names = [normalise(n) for c in mapping.columns for n in {*map(normalise, c.names)}]
            names += [normalise(name) for name in mapping.drop]
            self.assertEqual(len(names), len(set(names)), mapping.source)
            fields = {f.name for f in mapping.model._meta.fields}
            fields -= {"id", "source_row", "extra", "amendments"}
            fields -= {f.name for f in CalculatedColumns._meta.get_fields()}
            targets = {c.target for c in mapping.columns} | mapping.constants.keys()
            self.assertEqual(fields, targets, mapping.source)


class BuildTests(SignedIn, TestCase):
    def test_maps_and_types_values(self):
        (build,) = publish()
        self.assertTrue(build.ok, (build.error, build.problems))
        self.assertEqual((build.new_columns, build.missing_columns), ([], []))
        item = IndicatorValue.objects.get()
        self.assertEqual((item.code, item.price_basis, item.value), ("C&L01", "real", 1.0))

    def test_old_names_and_spelling_differences_still_map(self):
        for old in ("LA_Information_LocalAuthority", "local authority"):
            (build,) = publish([old if c == "LocalAuthority" else c for c in COLUMNS])
            self.assertTrue(build.ok)
            self.assertEqual(IndicatorValue.objects.get().local_authority, "Angus")

    def test_new_column_is_reported_and_left_out(self):
        (build,) = publish([*COLUMNS, "Confidence"], [*ROW, "high"])
        self.assertTrue(build.ok)
        self.assertEqual(build.new_columns, ["Confidence"])

    def test_removed_column_is_left_empty_and_reported(self):
        columns, row = without("FG_Avg_Num_Real")
        (build,) = publish(columns, row)
        self.assertTrue(build.ok)
        self.assertEqual(build.missing_columns, ["family_numerator"])
        self.assertIsNone(IndicatorValue.objects.get().family_numerator)

    def test_unknown_name_for_key_column_keeps_previous_data(self):
        publish()
        (build,) = publish(["Council" if c == "LocalAuthority" else c for c in COLUMNS])
        self.assertFalse(build.ok)
        self.assertIn("local_authority", build.error)
        self.assertIn("Council", build.error)
        self.assertEqual(IndicatorValue.objects.count(), 1)
        self.assertContains(self.client.get("/data/"), "Needs your choice")
        self.assertEqual(build_stale(), [])  # not retried until something changes

    def test_mapping_change_rebuilds_without_a_new_download(self):
        columns, row = without("FG_Avg_Num_Real")
        publish(["Council" if c == "LocalAuthority" else c for c in columns], row)
        updated = replace(
            REAL,
            columns=tuple(
                replace(c, names=(*c.names, "Council"))
                if c.target == "local_authority"
                else replace(c, if_missing=IGNORE)
                for c in REAL.columns
            ),
        )
        with (
            patch.object(build_module, "MAPPINGS", (updated,)),
            patch.object(build_module, "logger"),
        ):
            (build,) = build_stale()
        self.assertTrue(build.ok)
        self.assertEqual(build.missing_columns, [])
        self.assertEqual(IndicatorValue.objects.get().local_authority, "Angus")

    def test_two_columns_for_one_target_are_refused(self):
        (build,) = publish([*COLUMNS, "LGBF Year"], [*ROW, "2011-12"])
        self.assertFalse(build.ok)

    def test_bad_rows(self):
        blank = [""] * len(ROW)
        for rows, ok in (([ROW, blank], True), ([ROW, ["x"]], False)):
            self.assertIs(publish(COLUMNS, *rows)[0].ok, ok)
        (build,) = publish(COLUMNS, [*ROW[:4], "n/a", *ROW[5:]])
        self.assertEqual(build.unreadable_values, {"value": {"count": 1, "example": "n/a"}})
        self.assertIsNone(IndicatorValue.objects.get().value)

    def test_blank_row_with_a_row_counter_is_skipped(self):
        (build,) = publish(["Column1", *COLUMNS], ["0", *ROW], ["1", *[""] * len(ROW)])
        self.assertTrue(build.ok)
        self.assertEqual(build.row_count, 1)

    def test_duplicates_keep_the_last_row(self):
        (build,) = publish(COLUMNS, ROW, ROW)
        self.assertEqual(build.duplicates, {"dropped": 1, "conflicting": 0, "example": ""})
        self.assertFalse(build.to_review)
        (build,) = publish(COLUMNS, ROW, [*ROW[:4], "7", *ROW[5:]])
        self.assertEqual(build.duplicates["conflicting"], 1)
        self.assertEqual(build.duplicates["example"], "C&L01 / Angus / 2010-11")
        self.assertTrue(build.to_review)
        self.assertEqual(IndicatorValue.objects.get().value, 7)
        self.assertContains(self.client.get("/data/"), "1 disagreed")

    def test_unchanged_source_is_not_rebuilt(self):
        publish()
        self.assertEqual(publish(), [])
        self.assertEqual(Build.objects.count(), 1)


MANY = [
    [f"C&L{n:02}", council, "2010-11", "Rural", str(n), *[str(n * k) for k in range(2, 10)]]
    for n in range(1, 11)
    for council in ("Angus", "Fife", "Moray", "Stirling")
]


def renamed(old, new):
    return [new if c == old else c for c in COLUMNS]


class AutomaticMappingTests(SignedIn, TestCase):
    def test_renamed_column_is_recognised_by_its_values(self):
        publish(COLUMNS, *MANY)
        (build,) = publish(renamed("LocalAuthority", "Council"), *MANY)
        self.assertTrue(build.ok)
        self.assertEqual(build.guessed_columns, ["Council as local_authority"])
        self.assertContains(self.client.get("/data/"), "Guessed: Council as local_authority")
        # The guess still holds for the next version, whose values have moved on.
        (build,) = publish(renamed("LocalAuthority", "Council"), *MANY, ["C&L99", *ROW[1:]])
        self.assertTrue(build.ok)

    def test_similar_name_is_recognised_without_matching_values(self):
        (build,) = publish(renamed("LA_IndicatorReal", "LA_Indicator_Real_Terms"), *MANY)
        self.assertEqual(build.guessed_columns, ["LA_Indicator_Real_Terms as value"])

    def test_unrelated_or_unsuitable_column_is_not_guessed(self):
        publish(COLUMNS, *MANY)
        columns, _ = without("LA_Den_Real")
        rows = [[*without_cell(row, "LA_Den_Real"), "text"] for row in MANY]
        (build,) = publish([*columns, "LA_Den_Reals"], *rows)
        self.assertEqual((build.guessed_columns, build.missing_columns), ([], ["denominator"]))

    def test_two_equally_good_candidates_are_not_guessed(self):
        publish(COLUMNS, *MANY)
        columns = [*renamed("LocalAuthority", "Council"), "Area"]
        (build,) = publish(columns, *[[*row, row[1]] for row in MANY])
        self.assertFalse(build.ok)


def without_cell(row, name):
    position = COLUMNS.index(name)
    return row[:position] + row[position + 1 :]


class MappingPageTests(SignedIn, TestCase):
    url = "/mapping/lgbf_real/"

    def post(self, **data):
        page = self.client.get(self.url)
        with patch.object(build_module, "logger"):
            return self.client.post(self.url, {"snapshot": page.context["snapshot"].pk, **data})

    def test_choose_a_column_then_go_back_to_automatic(self):
        publish(renamed("LocalAuthority", "Place"))
        self.assertContains(self.client.get(self.url), "Needs your choice")
        self.assertRedirects(self.post(**{"target:local_authority": "place"}), self.url)
        self.assertEqual(IndicatorValue.objects.get().local_authority, "Angus")
        # The choice carries over to later versions.
        with unchecked():  # swaps one council for another
            (build,) = publish(renamed("LocalAuthority", "Place"), [ROW[0], "Fife", *ROW[2:]])
        self.assertTrue(build.ok)
        self.post(reset="1")
        self.assertFalse(MappingChoice.objects.exists())

    def test_override_beats_automatic(self):
        publish()
        self.post(**{"target:numerator": "ladenreal", "target:denominator": "lanumeratorreal"})
        item = IndicatorValue.objects.get()
        self.assertEqual((item.numerator, item.denominator), (3.0, 2.0))

    def test_keep_a_new_column(self):
        publish([*COLUMNS, "Data Quality", "Other"], [*ROW, "high", "x"])
        self.post(**{"extra:dataquality": "Data Quality"})
        self.assertEqual(IndicatorValue.objects.get().extra, {"data_quality": "high"})
        self.assertEqual(Build.objects.first().new_columns, [])  # "Other" was left out knowingly

    def test_accept_a_removed_column(self):
        columns, row = without("FG_Avg_Num_Real")
        publish(columns, row)
        self.post(**{"target:family_numerator": "none"})
        self.assertEqual(Build.objects.first().missing_columns, [])

    def test_saving_the_page_confirms_a_guess(self):
        publish(renamed("LA_IndicatorReal", "LA_Indicator_Real_Terms"))
        page = self.client.get(self.url)
        chosen = {f"target:{c['target']}": c["selected"] for c in page.context["columns"]}
        self.post(**chosen)
        self.assertEqual(Build.objects.first().guessed_columns, [])
        self.assertTrue(Build.objects.first().ok)

    def test_bad_choices_are_refused(self):
        publish([*COLUMNS, "New"], [*ROW, "x"])
        for data in (
            {"target:code": "year", "target:year": "year"},
            {"target:code": "none"},
            {"target:code": "nonsense"},
            {"extra:new": "code"},
            {"extra:new": "£"},
            {"snapshot": "0"},
        ):
            self.assertEqual(self.post(**data).status_code, 400, data)
        self.assertFalse(MappingChoice.objects.exists())

    def test_unknown_source(self):
        self.assertEqual(self.client.get("/mapping/nope/").status_code, 404)


def with_value(value, row=ROW):
    return [*row[:4], value, *row[5:]]


class AmendmentTests(SignedIn, TestCase):
    def changes(self):
        return [a["changes"] for a in IndicatorValue.objects.get(year="2010-11").amendments or []]

    def test_latest_figures_are_the_row_and_earlier_ones_the_history(self):
        publish(COLUMNS, ROW)
        self.assertIsNone(IndicatorValue.objects.get().amendments)
        (build,) = publish(COLUMNS, with_value("1.5"))
        self.assertEqual(build.amended_rows, 1)
        publish(COLUMNS, with_value("1.50000001"), [*ROW[:2], "2011-12", *ROW[3:]])  # rounding
        with unchecked():  # drops a year, which the checks would hold back
            publish(COLUMNS, with_value(""))
        self.assertIsNone(IndicatorValue.objects.get().value)
        self.assertEqual(
            self.changes(),
            [{"value": {"from": 1.0, "to": 1.5}}, {"value": {"from": 1.50000001, "to": None}}],
        )
        self.assertEqual(Build.objects.first().withdrawn_rows, 1)

    def test_figure_published_late_is_not_an_amendment(self):
        publish(COLUMNS, with_value(""))
        publish(COLUMNS, ROW)
        self.assertEqual(self.changes(), [])

    def test_mapping_change_reads_the_history_again(self):
        publish(COLUMNS, ROW)
        publish(COLUMNS, with_value("1.5"))
        publish(renamed("LA_IndicatorReal", "Figure"), with_value("1.7"))
        self.assertFalse(Build.objects.first().ok)
        with patch.object(build_module, "logger"):
            page = self.client.get("/mapping/lgbf_real/")
            data = {"snapshot": page.context["snapshot"].pk, "target:value": "figure"}
            self.client.post("/mapping/lgbf_real/", data)
        self.assertEqual(
            self.changes(),
            [{"value": {"from": 1.0, "to": 1.5}}, {"value": {"from": 1.5, "to": 1.7}}],
        )

    def correct(self, *claims):
        """Publish a list of corrections with (council, new, old) values."""
        names = ["Indicator Code", "LocalAuthority", "Year"]
        names += [
            f"{figure} {when} value"
            for figure in ("Indicator", "Numerator", "Denominator")
            for when in ("new", "old")
        ]
        rows = [["C&L01", who, "2010-11", new, old, "", "", "", ""] for who, new, old in claims]
        out = io.StringIO()
        csv.writer(out).writerows([names, *rows])
        with patch.object(build_module, "logger"):
            run(out.getvalue().encode(), replace(SOURCES[5], format="csv"))
            build_stale()

    def outcomes(self):
        claims = IndicatorValue.objects.get(local_authority="Angus").reported_corrections or []
        return [claim["outcome"] for claim in claims]

    def test_published_corrections_are_checked_and_never_become_amendments(self):
        publish(COLUMNS, with_value("3.394"))
        self.correct(("Angus", "3.39", "3.07"), ("Fife", "5", "4"))
        self.assertEqual(self.changes(), [])
        self.assertEqual(self.outcomes(), ["not checked"])

        # A change we saw for ourselves confirms a claim about it.
        publish(COLUMNS, with_value("3.5"))
        self.correct(("Angus", "3.5", "3.39"), ("Angus", "3.39", "3.07"))
        self.assertEqual(self.changes(), [{"value": {"from": 3.394, "to": 3.5}}])
        self.assertEqual(self.outcomes(), ["not checked", "confirmed"])
        self.assertContains(self.client.get("/indicators/C&L01/"), "Reported by publisher")


class CorrectionTests(SimpleTestCase):
    def test_rounding_is_not_a_change(self):
        for before, now, expected in (
            (0.33, 0.332315211, True),
            (0.5, 0.4973, True),
            (0.94, 0.934817214, False),
            (0.4, 0.42, False),
            (96.0, 96.4, False),
            (0.945, 1.0, False),
            (189477.0, 189478.0, False),
            (3.0, None, False),
            ("Urban", "Rural", False),
        ):
            self.assertEqual(same(before, now), expected, (before, now))

    def test_outcomes(self):
        found = datetime(2026, 12, 17, tzinfo=UTC)
        for old, new, basis, expected in (
            (3.07, 9.0, "cash", "disagrees"),
            (3.07, 9.0, "real", None),  # the list may mean cash
            (None, 3.4, "cash", None),  # published late, not corrected
            (1.0, 3.4, "cash", "not checked"),
        ):
            blank = {"numerator": None, "denominator": None}
            claim = (found, {"value": old, **blank}, {"value": new, **blank})
            result = check_corrections(3.4, None, [claim, claim], basis)
            outcomes = [item["outcome"] for item in result] if result else None
            self.assertEqual(outcomes, [expected] if expected else None, (old, new, basis))
