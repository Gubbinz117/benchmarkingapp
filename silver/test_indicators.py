from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.test import SimpleTestCase, TestCase

from accounts.models import User
from accounts.testing import SignedIn

from . import enrich as enrich_module
from . import layer
from .calculate import aim_change, calculate, rank_amendments, ranks
from .enrich import enrich_stale
from .formats import format_number, is_valid
from .models import (
    Enrichment,
    Indicator,
    IndicatorAverage,
    IndicatorEdit,
    IndicatorInfo,
    IndicatorMetadata,
    IndicatorValue,
)
from .properties import PROPERTIES, default_aim, defaults, repo_values


def rows(*figures):
    return [{"value": value} for value in figures]


class CalculateTests(SimpleTestCase):
    def test_ranks(self):
        for aim, target, expected in (
            ("lower", None, [1, 2, 2, 4]),
            ("higher", None, [4, 2, 2, 1]),
            ("target", 2.5, [4, 1, 1, 1]),
            ("target", None, [None] * 4),
            ("none", None, [None] * 4),
        ):
            self.assertEqual(ranks(rows(1, 2, 2, 3), aim, target), expected, aim)
        # 0.9 and 1.1 are equally far from 1, whatever floating point thinks.
        self.assertEqual(ranks(rows(0.9, 1.1), "target", 1), [1, 1])

    def test_aim_change(self):
        for before, now, aim, target, percentage, expected in (
            (10, 8, "lower", None, False, 0.2),
            (10, 8, "higher", None, False, -0.2),
            (-10, -8, "higher", None, False, 0.2),
            (0.5, 0.6, "higher", None, True, 0.1),
            (0, 0.6, "higher", None, True, 0.6),
            (0, 5, "higher", None, False, None),
            (0, 0, "higher", None, False, 0),
            (0.8, 1.1, "target", 1, True, 0.1),
            (1, 2, "none", None, False, None),
        ):
            result = aim_change(before, now, aim, target, percentage)
            case = (before, now, aim)
            if expected is None:
                self.assertIsNone(result, case)
            else:
                self.assertAlmostEqual(result, expected, msg=case)

    def test_history_and_averages(self):
        indicator = SimpleNamespace(
            aim="lower",
            target=None,
            measure_type="Cost",
            numerator_multiplier=1000,
            denominator_multiplier=None,
        )
        source = [
            {
                "local_authority": council,
                "year": year,
                "family_group": "Urban",
                "value": value,
                "numerator": value,
                "denominator": 1000,
                "scotland_value": 5,
                "family_value": 6,
            }
            for council, year, value in (
                ("Angus", "2012-13", 2.0),
                ("Angus", "2010-11", 8.0),
                ("Angus", "2011-12", None),
                ("Fife", "2010-11", 4.0),
                ("Fife", "2012-13", 4.0),
            )
        ]
        results, averages = calculate(source, indicator)
        row = next(r for r in results if r["local_authority"] == "Angus" and r["is_latest"])
        self.assertEqual((row["year"], row["previous_year"]), ("2012-13", "2010-11"))
        self.assertEqual((row["scot_rank"], row["previous_scot_rank_change"]), (1, 1))
        self.assertEqual((row["scaled_numerator"], row["first_value_change"]), (2000, -6))
        self.assertEqual(row["first_aim_change"], 0.75)
        average = next(a for a in averages if a["year"] == "2010-11" and a["group"] == "Scotland")
        self.assertEqual((average["value_mean"], average["published"]), (6, 5))
        self.assertEqual(average["ratio"], 6)


class RankAmendmentTests(SimpleTestCase):
    def test_rank_changes_from_any_councils_amendment(self):
        def row(council, value, amendments=None, group="1"):
            return {
                "local_authority": council,
                "value": value,
                "family_group": group,
                "amendments": amendments,
            }

        fife_amended = [
            {"found": "2026-02-01T00:00", "changes": {"value": {"from": 5.0, "to": 1.0}}}
        ]
        rows = [
            row("Fife", 1.0, fife_amended),
            row("Angus", 2.0),
            row("Moray", 3.0, group="2"),
        ]
        found = rank_amendments(rows, "higher", None)
        fife, angus, moray = found
        self.assertEqual(
            fife[0]["changes"],
            {"scot_rank": {"from": 1, "to": 3}, "family_rank": {"from": 1, "to": 2}},
        )
        # Angus's own figure never changed, but Fife's amendment moved it up.
        self.assertEqual(
            angus[0]["changes"],
            {"scot_rank": {"from": 3, "to": 2}, "family_rank": {"from": 2, "to": 1}},
        )
        self.assertEqual(angus[0]["because"], ["Fife"])
        self.assertEqual(moray[0]["changes"], {"scot_rank": {"from": 2, "to": 1}})
        # Without an aim there are no ranks, and without amendments nothing changed.
        self.assertEqual(rank_amendments(rows, "none", None), [None, None, None])
        self.assertEqual(
            rank_amendments([row("Fife", 1.0), row("Angus", 2.0)], "lower", None), [None, None]
        )

    def test_later_amendments_are_compared_with_the_one_before(self):
        history = [
            {"found": "2026-01-01", "changes": {"value": {"from": 9.0, "to": 4.0}}},
            {"found": "2026-03-01", "changes": {"value": {"from": 4.0, "to": 1.0}}},
        ]
        rows = [
            {"local_authority": "Fife", "value": 1.0, "family_group": "1", "amendments": history},
            {"local_authority": "Angus", "value": 2.0, "family_group": "1", "amendments": None},
            {"local_authority": "Moray", "value": 5.0, "family_group": "1", "amendments": None},
        ]
        fife = rank_amendments(rows, "higher", None)[0]
        # 9 to 4: first to second. 4 to 1: second to third.
        self.assertEqual(
            [item["changes"]["scot_rank"] for item in fife],
            [{"from": 1, "to": 2}, {"from": 2, "to": 3}],
        )


class FormatTests(SimpleTestCase):
    def test_formats(self):
        for value, pattern, expected in (
            (0.1234, "0.0%", "12.3%"),
            (0.63, "##%", "63%"),
            (1234.5, "£#,###", "£1,234"),
            (63.785, "£#,###.##", "£63.78"),
            (64, "£#,###.##", "£64"),
            (98.28, "#.0", "98.3"),
            (-21.48, '0.0 "pp"', "-21.5 pp"),
            (-0.01, "0", "0"),
            (5, "'£ '0", "£ 5"),
            (None, "0", ""),
            (2.5, "", "2.50"),
        ):
            self.assertEqual(format_number(value, pattern), expected, pattern)
        self.assertFalse(is_valid('"0"'))

    def test_aims(self):
        for ranking, metadata, percentage, expected in (
            ("Ascending", "", False, ("lower", None)),
            ("Descending ", "", False, ("higher", None)),
            ("Absolute close 0", "Close to zero", True, ("target", 0)),
            ("Absolute", "Close to 100%", True, ("target", 1)),
            ("Absolute", "", True, ("target", None)),
            ("Something new", "", False, ("", None)),
        ):
            self.assertEqual(default_aim(ranking, metadata, percentage), expected)


class IndicatorTests(SignedIn, TestCase):
    code = "C&L01"
    url = "/indicators/C&L01/properties/"

    @classmethod
    def setUpTestData(cls):
        IndicatorInfo.objects.create(
            source_row=1,
            code=cls.code,
            title="Cost per visit",
            ranking_type="Ascending",
            measure_type="Cost",
            number_format="£0.00",
            series_break_text="One\r\nTwo",
            numerator_title="Net expenditure (£000)",
        )
        IndicatorMetadata.objects.create(source_row=1, code=cls.code, description="About visits")
        for basis in ("real", "cash"):
            for council, value in (("Angus", 2.0), ("Fife", 4.0)):
                for year, factor in (("2010-11", 1), ("2011-12", 2)):
                    IndicatorValue.objects.create(
                        source_row=1,
                        price_basis=basis,
                        code=cls.code,
                        local_authority=council,
                        year=year,
                        family_group="Urban",
                        value=value * factor,
                        numerator=value * factor,
                        denominator=1000,
                    )

    def setUp(self):
        super().setUp()
        with patch.object(enrich_module, "logger"):
            enrich_stale()

    def edit(self, *changes):
        body = [{"code": self.code, "name": name, "value": value} for name, value in changes]
        return self.client.post("/indicators/edit", body, content_type="application/json")

    def save(self, **changes):
        response = self.edit(*changes.items())
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def test_every_property_has_a_column(self):
        fields = {f.name for f in Indicator._meta.fields} - {"id", "owner", "code"}
        fields -= {"edited", "own_figures"}
        self.assertEqual(fields, {item.name for item in PROPERTIES})

    def test_starts_from_both_spatial_hub_files(self):
        item = Indicator.objects.get()
        self.assertEqual((item.title, item.description), ("Cost per visit", "About visits"))
        self.assertEqual((item.aim, item.sort_code), ("lower", "C&L 01"))
        self.assertEqual((item.numerator_multiplier, item.denominator_multiplier), (1000, 1))
        self.assertEqual((IndicatorValue.objects.count(), IndicatorAverage.objects.count()), (8, 8))

    def test_the_sources_own_value_isnt_an_edit(self):
        # Browsers may send line breaks as CRLF.
        saved = self.save(title="Cost per visit", series_break_text="One\r\nTwo", aim="lower")
        self.assertFalse(any(cell["edited"] for cell in saved["cells"]))
        self.assertFalse(IndicatorEdit.objects.exists())

    def test_undo_and_going_back_to_the_source(self):
        first = self.save(committee="Finance")
        second = self.save(committee="Audit", aim="Higher is better")
        self.assertEqual([c["text"] for c in second["cells"]], ["Audit", "Higher is better"])
        self.assertEqual(second["cells"][1]["source"], "Lower is better")
        self.assertEqual(second["rows"], {self.code: {"problem": "", "edited": True}})
        self.save(**{change["name"]: change["value"] for change in second["undo"]})
        self.assertEqual(IndicatorEdit.objects.get().values, {"committee": "Finance"})
        self.save(**{change["name"]: change["value"] for change in first["undo"]})
        self.assertFalse(IndicatorEdit.objects.exists())

    def test_a_target_can_follow_the_aim(self):
        saved = self.save(aim="target")
        self.assertIn("target value", saved["rows"][self.code]["problem"])
        self.assertEqual(self.save(target="3")["rows"][self.code]["problem"], "")

    def test_edit_recalculates_and_survives_new_source_data(self):
        self.save(aim="higher", committee="Finance", axis_min="1.5")
        best = layer.values(self.user).filter(scot_rank=1).values_list("local_authority", flat=True)
        self.assertEqual(set(best), {"Fife"})
        self.assertIsNone(enrich_stale())  # the save already brought everything up to date

        IndicatorInfo.objects.update(title="New title")
        with patch.object(enrich_module, "ENRICH_VERSION", 99):
            with patch.object(enrich_module, "logger"):
                enrich_stale()
        item = layer.indicators(self.user).get()
        self.assertEqual((item.title, item.aim, item.committee), ("New title", "higher", "Finance"))
        self.assertEqual(item.edited, ["aim", "axis_min", "committee"])
        page = self.client.get(self.url)
        self.assertContains(page, 'data-source="Lower is better" class="edited"')
        self.assertContains(page, f"Version {settings.APP_VERSION}")

        self.save(aim=None, axis_min=None, committee=None)
        self.assertEqual(layer.indicators(self.user).get().aim, "lower")
        self.assertFalse(IndicatorEdit.objects.exists())

    def test_edits_affect_only_the_person_who_made_them(self):
        other = User.objects.create(username="other")
        self.save(aim="higher")
        first = {
            user.username: {row.local_authority for row in layer.values(user).filter(scot_rank=1)}
            for user in (self.user, other)
        }
        self.assertEqual(first, {"tester": {"Fife"}, "other": {"Angus"}})
        for user in (self.user, other):
            self.assertEqual(layer.indicators(user).count(), 1)
            self.assertEqual(layer.values(user).count(), 8)
            self.assertEqual(layer.averages(user).count(), 8)
        own_changes = {a.value_mean for a in layer.averages(self.user)}
        self.assertEqual(own_changes, {a.value_mean for a in layer.averages(other)})

        self.client.force_login(other)
        self.assertNotContains(self.client.get(self.url), 'class="edited"')
        self.save(committee="Theirs")
        self.assertNotEqual(layer.indicators(self.user).get().committee, "Theirs")

        # A full rebuild keeps both, and removing a person removes their layer.
        with patch.object(enrich_module, "ENRICH_VERSION", 99):
            with patch.object(enrich_module, "logger"):
                enrich_stale()
        self.assertEqual(layer.indicators(self.user).get().aim, "higher")
        self.assertEqual(layer.indicators(other).get().committee, "Theirs")
        self.user.delete()
        self.assertEqual(IndicatorValue.objects.count(), 8)

    def test_edits_that_dont_affect_ranks_share_the_figures(self):
        self.save(committee="Finance")
        self.assertFalse(Indicator.objects.get(owner=self.user).own_figures)
        self.assertEqual(IndicatorValue.objects.count(), 8)
        self.assertEqual(layer.values(self.user).count(), 8)

    def test_repo_values_are_valid_and_used(self):
        for code in repo_values():
            defaults(code)
        self.assertEqual(defaults("CHN04")["axis_max"], 0.8)
        self.assertIn("2019-20", defaults("CHN04")["dashed_years"])
        self.assertEqual(defaults("CHN04")["report_group"], "Education")

    def test_source_text_can_be_blanked(self):
        self.save(description="")
        self.assertEqual(layer.indicators(self.user).get().description, "")
        self.assertEqual(IndicatorEdit.objects.get().values, {"description": ""})

    def test_one_bad_value_means_nothing_is_saved(self):
        for name, value in (
            ("aim", "sideways"),
            ("axis_max", "lots"),
            ("axis_max", "nan"),
            ("numerator_multiplier", "0"),
            ("number_format", "pounds"),
            ("title", " "),
            ("owner", "1"),
            ("committee", 5),
        ):
            response = self.edit(("committee", "Typed in"), (name, value))
            self.assertEqual(response.status_code, 400, name)
            self.assertTrue(response.json()["error"])
        for body in ("", "{}", "[1]", '[{"code": "nope", "name": "unit", "value": "x"}]'):
            response = self.client.post("/indicators/edit", body, content_type="application/json")
            self.assertIn(response.status_code, (200, 400), body)
        self.assertFalse(IndicatorEdit.objects.exists())

    def test_edit_while_out_of_date_leaves_the_full_recalculation_due(self):
        with patch.object(enrich_module, "ENRICH_VERSION", 99):
            self.save(committee="Finance")
            with patch.object(enrich_module, "logger"):
                self.assertIsNotNone(enrich_stale())
        self.assertEqual(Enrichment.objects.first().row_count, 8)

    def test_pages(self):
        self.assertContains(self.client.get("/indicators/"), "C&amp;L 01")
        self.assertContains(self.client.get("/indicators/?columns=display"), "Number format")
        page = self.client.get("/indicators/C&L01/?basis=cash")
        self.assertContains(page, "£4.00")
        self.assertContains(page, "+100.0%")
        self.assertContains(page, "Worse")
        for url in ("/indicators/nope/", "/indicators/nope/properties/"):
            self.assertEqual(self.client.get(url).status_code, 404)
