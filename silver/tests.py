import csv
import io
from dataclasses import replace
from unittest.mock import patch

from django.test import TestCase

from bronze.tests import run
from silver import build as build_module

from .build import build_stale, normalise
from .mappings import IGNORE, MAPPINGS
from .models import Build, IndicatorValue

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
            fields = {f.name for f in mapping.model._meta.fields} - {"id", "source_row"}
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
        self.assertContains(self.client.get("/"), "Needs a mapping change")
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
