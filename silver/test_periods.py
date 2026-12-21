"""The periods LGBF figures really cover (periods.py), set in silver and shown on the pages."""

import json
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.test import SimpleTestCase, TestCase

from accounts.testing import SignedIn

from . import enrich as enrich_module
from . import packs, periods
from .enrich import enrich_stale
from .models import IndicatorAverage, IndicatorInfo, IndicatorMetadata, IndicatorValue

RULES = json.loads((Path(settings.BASE_DIR) / "packs/lgbf/2.json").read_text())["periods"]


class LabelTests(SimpleTestCase):
    def label(self, code, year, stated=""):
        return periods.label(code, year, RULES, stated)

    def test_each_kind(self):
        self.assertEqual(self.label("ENV06", "2024-25"), ("2024", "calendar", "proved"))
        self.assertEqual(self.label("ECON12a", "2024-25"), ("2025-03", "month", "proved"))
        self.assertEqual(self.label("ECON07", "2024-25"), ("2025-04", "month", "proved"))
        self.assertEqual(self.label("CHN18", "2025-26"), ("2025-12-31", "date", "stated"))
        self.assertEqual(self.label("CHN10", "2024-25"), ("2022+2023+2024", "pooled", "proved"))
        self.assertEqual(self.label("ENV04b", "2025-26")[0], "2024-25+2025-26")

    def test_exceptions_and_years_no_rule_fits(self):
        self.assertEqual(self.label("ECON08", "2023-24"), ("2025-07", "month", "proved"))
        self.assertEqual(self.label("ECON08", "2024-25"), ("2025-07", "month", "proved"))
        self.assertEqual(self.label("ECON08", "2018-19"), ("2018-19", "", ""))  # not proved
        self.assertEqual(self.label("ECON08", "2026-27"), ("2026-27", "", ""))  # nor the future
        self.assertEqual(self.label("CHN10", "2022-23"), ("2022-23", "", ""))  # the COVID gap

    def test_no_rule_follows_the_metadata(self):
        self.assertEqual(
            self.label("HSN01b", "2024-25", "Financial Year"), ("2024-25", "financial", "stated")
        )
        self.assertEqual(
            self.label("CHN04", "2024-25", "Academic Year")[1:], ("academic", "stated")
        )
        self.assertEqual(self.label("ECON11", "2024-25", "Calendar Year"), ("2024-25", "", ""))

    def test_as_people_read_them(self):
        self.assertEqual(periods.shown("2025-03", "month"), "March 2025")
        self.assertEqual(periods.shown("2025-12-31", "date"), "31 December 2025")
        self.assertEqual(periods.shown("2022+2023+2024", "pooled"), "2022 to 2024")
        self.assertEqual(periods.shown("2019+2022+2023", "pooled"), "2019, 2022 and 2023")
        self.assertEqual(periods.shown("2024", "calendar"), "2024")

    def test_only_the_allowed_shape(self):
        pack = json.loads((Path(settings.BASE_DIR) / "packs/lgbf/2.json").read_text())
        packs.validate(pack)
        for bad in (
            {"ENV06": {"kind": "fortnight", "basis": "proved"}},
            {"ENV06": {"kind": "calendar", "basis": "guessed"}},
            {"ENV06": {"kind": "calendar", "basis": "proved", "run": "x"}},
            {"ENV06": {"kind": "calendar", "basis": "proved", "years": {"2024": None}}},
            {"ENV06": {"kind": "calendar", "basis": "proved",
                       "years": {"2024-25": {"period": "<b>", "basis": "proved"}}}},
        ):  # fmt: skip
            with self.subTest(bad=bad), self.assertRaises(packs.PackError):
                packs.validate({**pack, "periods": bad})


class SilverTests(SignedIn, TestCase):
    code = "ENV06"

    @classmethod
    def setUpTestData(cls):
        IndicatorInfo.objects.create(source_row=1, code=cls.code, title="Recycled",
                                     ranking_type="Descending", number_format="0.0%")  # fmt: skip
        IndicatorMetadata.objects.create(
            source_row=1, code=cls.code, reporting_period="Calendar Year"
        )
        for basis in ("real", "cash"):
            for council, value in (("Angus", 0.5), ("Fife", 0.6)):
                IndicatorValue.objects.create(source_row=1, price_basis=basis, code=cls.code,
                                              local_authority=council, year="2024-25",
                                              family_group="Urban", value=value)  # fmt: skip

    def setUp(self):
        super().setUp()
        with (
            patch.object(enrich_module, "period_rules", return_value=RULES),
            patch.object(enrich_module, "logger"),
        ):
            enrich_stale()

    def test_figures_and_averages_carry_the_period_and_keep_the_lgbf_label(self):
        row = IndicatorValue.objects.get(local_authority="Fife", price_basis="cash")
        self.assertEqual((row.year, row.period, row.period_kind, row.period_basis),
                         ("2024-25", "2024", "calendar", "proved"))  # fmt: skip
        self.assertEqual(row.value, 0.6)  # the figure itself never changes
        average = IndicatorAverage.objects.filter(code=self.code).first()
        self.assertEqual(average.period, "2024")

    def test_the_pages_show_the_period_with_the_lgbf_label(self):
        page = self.client.get(f"/indicators/{self.code}/")
        self.assertContains(
            page, '<option value="2024-25" selected>2024 (LGBF 2024-25)</option>', html=True
        )
        IndicatorValue.objects.update(is_latest=True)
        self.user.council = "Fife"
        self.user.save()
        self.assertContains(self.client.get("/"), "LGBF 2024-25")

    def test_new_rules_redo_the_labels(self):
        with (
            patch.object(enrich_module, "period_rules", return_value={}),
            patch.object(enrich_module, "logger"),
        ):
            self.assertIsNotNone(enrich_stale())
        row = IndicatorValue.objects.get(local_authority="Fife", price_basis="cash")
        self.assertEqual((row.period, row.period_basis), ("2024-25", ""))
