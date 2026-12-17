import csv
import io
from dataclasses import replace
from unittest.mock import patch

from django.test import TestCase

from bronze.tests import run
from silver import build as build_module

from .automap import normalise
from .build import build_stale
from .mappings import IGNORE, MAPPINGS
from .models import Build, IndicatorValue, MappingChoice

REAL = MAPPINGS[0]
COLUMNS = [column.names[0] for column in REAL.columns]
ROW = ["C&L01", "Angus", "2010-11", "Rural", *[str(n) for n in range(1, 10)]]


def publish(columns=COLUMNS, *rows):
    out = io.StringIO()
    csv.writer(out).writerows([columns, *(rows or [ROW])])
    run(out.getvalue().encode())
    with patch.object(build_module, "logger"):
        return build_stale()


def without(name):
    position = COLUMNS.index(name)
    drop = lambda items: items[:position] + items[position + 1 :]  # noqa: E731
    return drop(COLUMNS), drop(ROW)


class MappingTests(TestCase):
    def test_names_lead_to_one_place_and_targets_exist(self):
        for mapping in MAPPINGS:
            names = [normalise(n) for c in mapping.columns for n in {*map(normalise, c.names)}]
            names += [normalise(name) for name in mapping.drop]
            self.assertEqual(len(names), len(set(names)), mapping.source)
            fields = {f.name for f in mapping.model._meta.fields} - {"id", "source_row", "extra"}
            targets = {c.target for c in mapping.columns} | mapping.constants.keys()
            self.assertEqual(fields, targets, mapping.source)


class BuildTests(TestCase):
    def test_maps_and_types_values(self):
        (build,) = publish()
        self.assertTrue(build.ok)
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
        self.assertContains(self.client.get("/clean/"), "Needs your choice")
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
        for rows, ok in (([ROW, blank], True), ([ROW, ROW], False), ([ROW, ["x"]], False)):
            self.assertIs(publish(COLUMNS, *rows)[0].ok, ok)
        (build,) = publish(COLUMNS, [*ROW[:4], "n/a", *ROW[5:]])
        self.assertEqual(build.unreadable_values, {"value": {"count": 1, "example": "n/a"}})
        self.assertIsNone(IndicatorValue.objects.get().value)

    def test_blank_row_with_a_row_counter_is_skipped(self):
        (build,) = publish(["Column1", *COLUMNS], ["0", *ROW], ["1", *[""] * len(ROW)])
        self.assertTrue(build.ok)
        self.assertEqual(build.row_count, 1)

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


class AutomaticMappingTests(TestCase):
    def test_renamed_column_is_recognised_by_its_values(self):
        publish(COLUMNS, *MANY)
        (build,) = publish(renamed("LocalAuthority", "Council"), *MANY)
        self.assertTrue(build.ok)
        self.assertEqual(build.guessed_columns, ["Council as local_authority"])
        self.assertContains(self.client.get("/clean/"), "Guessed: Council as local_authority")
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


class MappingPageTests(TestCase):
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
