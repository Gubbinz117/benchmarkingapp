import csv
import io
from unittest.mock import patch

from django.test import TestCase, override_settings

from accounts.models import Outbox, User
from bronze.tests import run
from silver import build as build_module
from silver import checks

from .checks import COUNCILS
from .mappings import MAPPINGS
from .models import Acceptance, Build, IndicatorValue

REAL = MAPPINGS[0]
COLUMNS = [column.names[0] for column in REAL.columns]
YEARS = ["2022-23", "2023-24"]
ALL = sorted(COUNCILS)


def rows(years=YEARS, councils=ALL, change=None):
    """Two indicators for every council: value = numerator / denominator × 100."""
    made = []
    for code in ("C&L01", "CHN10"):
        for number, council in enumerate(councils):
            for year in years:
                numerator, denominator = 50 + number, 200 + number * 3 + len(year)
                row = {
                    "code": code, "council": council, "year": year, "group": "1",
                    "value": numerator / denominator * 100, "numerator": numerator,
                    "denominator": denominator,
                }  # fmt: skip
                if change:
                    change(row)
                made.append(row)
    return made


def publish(made):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(COLUMNS)
    for row in made:
        figures = [row["value"], row["numerator"], row["denominator"], *[""] * 6]
        writer.writerow([row["code"], row["council"], row["year"], row["group"], *figures])
    run(out.getvalue().encode())
    with patch.object(build_module, "logger"):
        (build,) = build_module.build_stale()
    return build


def notices():
    return list(Outbox.objects.filter(kind="ntfy").values_list("subject", flat=True))


@override_settings(NTFY_URL="https://ntfy.example/topic")
class ChecksTests(TestCase):
    def setUp(self):
        few = patch.object(checks, "expected_indicators", return_value=0)  # these files have 2
        few.start()
        self.addCleanup(few.stop)
        self.admin = User.objects.create(username="admin", is_staff=True)
        self.first = publish(rows())

    def held(self, made, problem, before=None):
        build = publish(made)
        self.assertFalse(build.ok)
        self.assertTrue(any(problem in text for text in build.problems), build.problems)
        expected = len(rows()) if before is None else before
        self.assertEqual(IndicatorValue.objects.count(), expected)  # the old rows stay
        return build

    def test_a_good_version_loads(self):
        self.assertTrue(self.first.ok, self.first.problems)
        build = publish(rows(change=lambda r: r.update(value=r["value"] + 0.001)))
        self.assertTrue(build.ok, build.problems)

    def test_a_first_install_needs_every_council(self):
        IndicatorValue.objects.all().delete()
        self.held(rows(councils=sorted(COUNCILS)[:30]), "These councils are missing", before=0)

    def test_damaged_versions_are_held_back(self):
        self.held(rows(councils=sorted(COUNCILS)[:16]), "fewer than the current")

        def renamed(name):
            def change(row):
                if row["council"] == "Edinburgh City":
                    row["council"] = name

            return change

        self.held(rows(change=renamed("Edinburgh Council")), "not seen before: Edinburgh Council")
        # A spelling the rule pack knows is read as the LGBF's own.
        self.assertTrue(publish(rows(change=renamed("City of Edinburgh"))).ok)
        self.assertEqual(IndicatorValue.objects.filter(local_authority="Edinburgh City").count(), 4)

        def unit(row):
            if row["code"] == "CHN10":
                row["value"] *= 100
                row["numerator"] *= 100

        self.held(rows(change=unit), "as if the unit changed: CHN10")

        def swap(row):
            if row["code"] == "C&L01":
                row["numerator"], row["denominator"] = row["denominator"], row["numerator"]

        self.held(rows(change=swap), "columns may have been swapped: C&L01")

        def blank(row):
            if row["year"] == "2023-24":
                row["value"] = ""

        self.held(rows(change=blank), "Most figures are now blank for 2023-24")
        self.held(rows(years=["2022-23", "2023/24"]), "Years not written like 2024-25: 2023/24")

    def test_administrators_are_told_once_and_can_accept(self):
        build = self.held(rows(councils=sorted(COUNCILS)[:16]), "fewer")
        self.assertEqual(notices(), ["Indicators, real terms: new figures need a look"])
        self.assertNotIn("Fife", Outbox.objects.get().body)
        self.client.force_login(self.admin)
        page = self.client.get("/data/")
        self.assertContains(page, "New version held back")
        self.assertContains(page, '1<span class="hidden"> held back')
        someone = User.objects.create(username="someone")
        self.client.force_login(someone)
        self.assertEqual(
            self.client.post("/data/lgbf_real/accept", {"build": build.pk}).status_code, 403
        )
        self.client.force_login(self.admin)
        with patch.object(build_module, "logger"):
            self.client.post("/data/lgbf_real/accept", {"build": build.pk})
        latest = Build.objects.first()
        self.assertTrue(latest.ok)
        self.assertEqual(latest.accepted_by, "admin")
        self.assertEqual(IndicatorValue.objects.count(), len(rows()) // 2)
        self.assertEqual(Acceptance.objects.get().problems, build.problems)
        self.assertNotContains(self.client.get("/data/"), "held back</span>")

    def test_a_new_year_is_announced(self):
        build = publish(rows(years=[*YEARS, "2024-25"]))
        self.assertTrue(build.ok, build.problems)
        self.assertEqual(notices(), ["LGBF 2024-25 figures are in"])

    def test_a_guessed_number_column_must_repeat_the_figures(self):
        def renamed(made):
            out = io.StringIO()
            writer = csv.writer(out)
            writer.writerow([*COLUMNS[:4], "Indicator figure", *COLUMNS[5:]])
            for row in made:
                figures = [row["value"], row["numerator"], row["denominator"], *[""] * 6]
                writer.writerow([row["code"], row["council"], row["year"], row["group"], *figures])
            run(out.getvalue().encode())
            with patch.object(build_module, "logger"):
                return build_module.build_stale()[0]

        proved = renamed(rows())  # the same figures under a new name
        self.assertTrue(proved.ok, proved.problems)
        self.assertEqual(proved.guessed_columns, ["Indicator figure as value"])
        build = renamed(rows(change=lambda r: r.update(value=r["value"] * 1.5)))
        self.assertFalse(build.ok)
        self.assertIn("chosen by its name alone", build.problems[0])

    def test_an_unexpected_error_keeps_the_current_figures(self):
        with patch.object(build_module, "check", side_effect=RuntimeError("bug")):
            build = publish(rows(change=lambda r: r.update(value=1)))
        self.assertFalse(build.ok)
        self.assertIn("Something went wrong", build.error)
        self.assertEqual(IndicatorValue.objects.exclude(value=1).count(), len(rows()))
