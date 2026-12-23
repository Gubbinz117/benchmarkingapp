"""Council spending: loading the workbooks, holding back bad ones, and where it shows."""

import gzip
import json
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import Outbox
from accounts.testing import SignedIn
from bronze.models import OriginalFile, Snapshot
from core.models import CouncilGroup

from . import cost_checks, lfr, packs, prices, spending
from .indicator_views import per_what
from .models import (
    Build,
    CostCheck,
    CouncilSpending,
    Indicator,
    IndicatorValue,
    PriceFactor,
    RulePack,
)
from .test_lfr import PACK, book, capital, roads

SMALL = {**PACK, "councils": {"Fife": [], "Moray": []}}


def use_small_pack():
    RulePack.objects.create(
        source="lfr", number=1, content=SMALL, sha256="", state=RulePack.State.ACTIVE
    )


def save(content, source="lfr_2024-25_05", days=0):
    snapshot = Snapshot.objects.create(
        source=source, ingested_at=timezone.now() + timedelta(days=days), url="https://x",
        sha256=str(len(content)), size=1, encoding="xlsx", columns=[], row_count=0,
    )  # fmt: skip
    OriginalFile.objects.create(snapshot=snapshot, content=gzip.compress(content))
    return snapshot


def both(fife=None, moray=None):
    return book({"Fife": fife or roads(), "Moray": moray or roads()})


def amount(service, line, council="Fife", **more):
    return CouncilSpending.objects.get(
        local_authority=council, service_code=service, measure_code=line, **more
    )


def more_support():
    """The same roads form with £9k more support for construction, and totals to match."""
    rows = roads()
    for row in (8, 11, 16):
        rows[row][2] += 9
    return rows


class LoadTests(TestCase):
    def setUp(self):
        use_small_pack()

    def test_loads_a_workbook_once(self):
        save(both())
        self.assertEqual([b.ok for b in spending.build_spending()], [True])
        row = amount("roads.lighting", "gross")
        self.assertEqual((row.amount, row.year, row.unit), (44, "2024-25", "£000"))
        self.assertEqual((row.service_area, row.service_is_total), ("Roads and transport", False))
        self.assertTrue(row.measure_is_total)
        self.assertTrue(amount("roads.maintenance", "gross").service_is_total)
        self.assertEqual(spending.build_spending(), [])

    def test_leaves_out_what_is_zero_for_everyone_but_keeps_other_zeros(self):
        fife = roads()
        for column, net in ((4, 33), (5, 55)):
            fife[14][column] = fife[15][column] = 0
            fife[16][column] = net
        save(both(fife))
        spending.build_spending()
        income = CouncilSpending.objects.filter(measure_code="other_income")
        self.assertFalse(income.filter(service_code="roads.construction").exists())
        self.assertEqual(amount("roads.other", "other_income").amount, 0)

    def test_a_reissued_workbook_replaces_it_and_shows_what_changed(self):
        save(both())
        spending.build_spending()
        save(both(more_support()), days=1)
        (build,) = spending.build_spending()
        self.assertEqual((build.ok, build.amended_rows), (True, 3))
        row = amount("roads.construction", "support")
        self.assertEqual(row.amount, 10)
        self.assertEqual(row.amendments[0]["changes"], {"amount": {"from": 1.0, "to": 10.0}})
        self.assertIsNone(amount("roads.lighting", "gross").amendments)

    def test_a_workbook_with_problems_is_held_back(self):
        save(both())
        spending.build_spending()
        wrong = roads()
        wrong[10][3] = 60
        with patch("accounts.outbox.notify") as notify:
            for content in (both(wrong), book({"Fife": roads()}), b"not a workbook"):
                save(content, days=1)
                with self.assertLogs("silver.spending", "ERROR"):
                    (build,) = spending.build_spending()
                self.assertFalse(build.ok)
                self.assertEqual(amount("roads.winter", "other_spending").amount, 20)
                self.assertEqual(amount("roads.lighting", "gross", "Moray").amount, 44)
        self.assertEqual(notify.call_count, 3)
        self.assertNotIn("Fife", str(notify.call_args_list))

    def test_a_line_that_disappears_is_held_back(self):
        save(both())
        spending.build_spending()
        gone = [row for row in roads() if row[1:2] != ["All other income"]]
        save(both(gone, gone), days=1)
        with self.assertLogs("silver.spending", "ERROR"):
            (build,) = spending.build_spending()
        self.assertTrue(any("No longer there" in problem for problem in build.problems))

    def test_an_unknown_name_is_only_a_warning(self):
        # The services it's part of are totals, so leave those out too.
        odd = [[*row[:6], *([None] * 3)] for row in roads()]
        odd[4][8], odd[8][8], odd[10][8] = "Drones", 5, 6
        save(both(odd, odd))
        (build,) = spending.build_spending()
        self.assertTrue(build.ok, build.problems)
        self.assertIn("drones", build.warnings[0])

    @override_settings(NTFY_URL="https://ntfy.example/topic")
    def test_a_loaded_workbook_with_unknown_names_is_told_once(self):
        odd = [[*row[:6], *([None] * 3)] for row in roads()]
        odd[4][8], odd[8][8], odd[10][8] = "Drones", 5, 6
        save(both(odd, odd))
        spending.build_spending()
        spending.build_spending(only="lfr_2024-25_05")
        notice = Outbox.objects.get()
        self.assertEqual(notice.subject, "Council spending: new names")
        self.assertNotIn("rones", notice.body)

    def test_a_renamed_line_that_a_cost_needs_holds_a_new_year_back(self):
        save(both(), "lfr_2023-24_05")
        spending.build_spending()
        self.assertIn(("roads.maintenance", "support"), spending.year_before("lfr_2024-25_05"))
        renamed = roads(support="Back office")
        save(both(renamed, renamed))
        with patch.object(lfr, "check", return_value=[]), self.assertLogs("silver", "ERROR"):
            (build,) = spending.build_spending()
        self.assertFalse(build.ok)
        self.assertIn("ENV04a needs Road maintenance, Support services", build.problems[0])
        self.assertFalse(CouncilSpending.objects.filter(year="2024-25").exists())

    def test_replaying_past_years_finds_no_wrong_figures(self):
        renamed = roads(support="Support services costs")
        save(both(), "lfr_2023-24_05")
        save(both(renamed, renamed))
        content = json.dumps(
            {**SMALL, "lines": {**SMALL["lines"], "support": {
                **SMALL["lines"]["support"],
                "names": [*SMALL["lines"]["support"]["names"], "support services costs"],
            }}}
        )  # fmt: skip
        out = StringIO()
        with patch.object(packs, "built_in", return_value=[(1, content)]):
            call_command("replay_lfr", stdout=out)
        self.assertIn("2024-25 05: held back, 1 unknown names", out.getvalue())
        self.assertIn("No figure would have been wrong", out.getvalue())

    def test_newer_rules_rebuild_and_say_what_they_change(self):
        save(both())
        spending.build_spending()
        self.assertEqual(spending.changes(SMALL), ("", []))
        other = json.loads(json.dumps(SMALL))
        lines = other["returns"]["05"]["services"]
        names = lines["roads.lighting"]["names"]
        lines["roads.lighting"]["names"] = lines["parking"]["names"]
        lines["parking"]["names"] = names
        problem, changes = spending.changes(other)
        self.assertEqual(problem, "")
        self.assertIn("figures would change", changes[0])
        RulePack.objects.update(content=other)
        self.assertEqual(len(spending.build_spending()), 1)
        self.assertEqual(amount("roads.lighting", "gross").amount, 77)

    def test_rules_that_no_longer_cover_a_return_remove_its_rows(self):
        save(both())
        spending.build_spending()
        less = json.loads(json.dumps(SMALL))
        del less["returns"]["05"]
        RulePack.objects.update(content=less)
        spending.build_spending()
        self.assertFalse(CouncilSpending.objects.exists())
        self.assertEqual(spending.build_spending(), [])

    def test_a_held_file_does_not_block_new_rules(self):
        save(book({"Fife": roads()}))
        with self.assertLogs("silver.spending", "ERROR"):
            spending.build_spending()
        self.assertEqual(spending.changes(SMALL), ("", []))

    def test_breaks_and_older_years(self):
        rows = [[*row] for row in capital()]
        save(book({"Fife": rows, "Moray": rows}), "lfr_2018-19_cr")
        spending.build_spending()
        self.assertEqual(amount("roads", "land").break_year, "")
        (item,) = (b for b in PACK["breaks"] if b.get("service") == "trading.harbours")
        self.assertEqual(item["year"], "2019-20")


def lgbf(year, factor, code="ENV04a", council="Fife", cash=1000.0):
    for basis, numerator in (("cash", cash), ("real", cash * factor)):
        IndicatorValue.objects.create(
            source_row=1, price_basis=basis, code=code, local_authority=council,
            year=year, family_group="", numerator=numerator, value=1,
        )  # fmt: skip


class PriceTests(TestCase):
    def setUp(self):
        use_small_pack()
        lgbf("2023-24", 1.25)
        lgbf("2024-25", 1.0)
        lgbf("2023-24", 1.0, code="CHN04")  # pupils, not money
        lgbf("2023-24", 1.3, code="ENV01a", cash=10)  # too small to show the factor

    def rebased(self, number):
        """Say the LGBF has a new version."""
        return patch.object(prices, "lgbf_key", return_value=str(number))

    def test_takes_each_years_factor_from_the_lgbf(self):
        self.assertEqual(prices.work_out(), {"2023-24": 1.25, "2024-25": 1.0})

    def test_a_year_whose_costs_disagree_has_no_factor(self):
        lgbf("2023-24", 1.4, code="ENV02a")
        with self.assertLogs("silver.prices", "ERROR"):
            self.assertEqual(prices.work_out(), {"2024-25": 1.0})

    def test_one_corrected_figure_does_not_spoil_the_year(self):
        for number in range(12):
            lgbf("2023-24", 1.25, council=f"Council {number}")
        lgbf("2023-24", 1.4, council="Moray")
        self.assertEqual(prices.work_out()["2023-24"], 1.25)

    def test_spending_follows_the_lgbf_when_its_base_year_moves(self):
        save(both(), "lfr_2023-24_05")
        save(both())
        save(both(), "lfr_2022-23_05")
        spending.build_spending()
        self.assertEqual(prices.base_year(), "2024-25")
        old = {"council": "Fife", "service": "roads.lighting", "line": "gross"}
        row = amount(**old, year="2023-24")
        self.assertEqual((row.amount, row.real_amount, row.real_comparable_amount), (44, 55, 55))
        self.assertIsNone(amount(**old, year="2022-23").real_amount)
        self.assertFalse(prices.refresh())
        IndicatorValue.objects.filter(price_basis="real", code="ENV04a").update(
            numerator=IndicatorValue.objects.filter(price_basis="cash").first().numerator * 2
        )
        with self.rebased(2):
            self.assertEqual(spending.build_spending(), [])
            self.assertFalse(prices.refresh())
        self.assertEqual(amount(**old, year="2023-24").real_amount, 88)
        self.assertEqual(amount(**old, year="2023-24").amount, 44)

    def test_a_factor_that_goes_leaves_a_blank_not_an_old_figure(self):
        save(both())
        spending.build_spending()
        IndicatorValue.objects.filter(year="2024-25").delete()
        with self.rebased(2):
            prices.refresh()
        self.assertIsNone(amount("roads.lighting", "gross").real_amount)

    def test_counts_are_not_adjusted(self):
        row = CouncilSpending(unit="Number", amount=5, comparable_amount=5)
        prices.set_real(row, 1.25)
        self.assertEqual(row.real_amount, 5)


class PageTests(SignedIn, TestCase):
    def setUp(self):
        super().setUp()
        use_small_pack()
        for code in ("ENV04a", "CHN04"):
            Indicator.objects.create(code=code, sort_code=code, title=code, aim="lower")
        IndicatorValue.objects.create(
            source_row=1, price_basis="cash", code="ENV04a", local_authority="Fife",
            year="2024-25", family_group="", numerator=61, value=1,
        )  # fmt: skip

    def load(self):
        save(both())
        rows = capital()
        rows[4].append("Capital Expenditure")
        rows[5] += [None, "Total"]
        rows[8].append(6)
        save(book({"Fife": rows, "Moray": rows}), "lfr_2024-25_cr")
        spending.build_spending()

    def test_the_spending_tab_adds_up_the_cost(self):
        url = "/indicators/ENV04a/spending/"
        self.assertContains(self.client.get(url), "aren't loaded yet", html=False)
        self.load()
        page = self.client.get(url + "?council=Fife&basis=cash")
        found = page.context
        # Gross isn't adjusted on this small form, so only support and capital count.
        self.assertEqual(found["sums"], [-5 + 6])
        self.assertEqual(found["published"], [61])
        self.assertContains(page, "Less Road maintenance: Support services")
        self.assertContains(page, "Winter maintenance", 0)

    def test_the_spending_tab_starts_in_real_terms(self):
        self.load()
        url = "/indicators/ENV04a/spending/?council=Fife"
        IndicatorValue.objects.create(
            source_row=1, price_basis="real", code="ENV04a", local_authority="Fife",
            year="2024-25", family_group="", numerator=122, value=1,
        )  # fmt: skip
        page = self.client.get(url)
        self.assertEqual(page.context["sums"], [None])  # no factor yet
        PriceFactor.objects.create(year="2024-25", factor=2, key="x")
        for row in CouncilSpending.objects.all():
            prices.set_real(row, 2)
            row.save()
        page = self.client.get(url)
        self.assertEqual((page.context["sums"], page.context["published"]), ([2], [122]))
        self.assertContains(page, "same inflation adjustment")
        self.assertContains(self.client.get("/data/"), "lfr")

    def test_shows_the_cost_per_unit_so_it_adds_up_to_the_indicators_value(self):
        self.load()
        Indicator.objects.filter(code="ENV04a").update(
            title="Cost of roads per kilometre", numerator_multiplier=1000, number_format="£0.00"
        )
        IndicatorValue.objects.update(value=12.5, denominator=80, scaled_denominator=80)
        url = "/indicators/ENV04a/spending/?council=Fife&basis=cash"
        page = self.client.get(url)
        self.assertEqual((page.context["sums"], page.context["published"]), ([12.5], [12.5]))
        self.assertContains(page, "Per kilometre")
        self.assertContains(page, "£687.50")  # £55k of road maintenance over 80 km
        page = self.client.get(url + "&show=total")
        self.assertEqual((page.context["sums"], page.context["published"]), ([1], [61]))
        # Without a divisor it can only show totals.
        IndicatorValue.objects.create(
            source_row=2, price_basis="cash", code="ENV04a", local_authority="Moray",
            year="2024-25", family_group="", numerator=5,
        )  # fmt: skip
        page = self.client.get(url.replace("Fife", "Moray"))
        self.assertEqual(page.context["show"], "total")

    def test_what_a_cost_is_per_comes_from_its_title(self):
        for title, expected in (
            ("Net cost per Waste collection per premises", "Per premises"),
            ("Cost of parks per 1,000 population", "Per 1,000 population"),
            ("Cost of parks", "As the indicator"),
            ("Cost per child per Week", "Per child per Week"),
            ("Costs per week per resident aged 65", "Per week per resident aged 65"),
            ("Spend on adults as a % of total spend", "Percentage of total spend"),
        ):
            self.assertEqual(per_what(title), expected)

    def test_compares_the_parts_of_the_cost_across_the_councils(self):
        self.load()
        IndicatorValue.objects.create(
            source_row=4, price_basis="cash", code="ENV04a", local_authority="Moray",
            year="2024-25", family_group="", numerator=61, value=1,
        )  # fmt: skip
        page = self.client.get("/indicators/ENV04a/spending/?council=Fife&basis=cash&group=all")
        self.assertEqual([row["council"] for row in page.context["across_rows"]], ["Fife", "Moray"])
        fife = page.context["across_rows"][0]["cells"]
        self.assertEqual(fife[-2:], [-5 + 6, 61])  # adds up to, and the LGBF's total
        self.assertContains(page, "The same parts across the councils")
        self.assertContains(page, "Group median")
        self.assertContains(page, 'class="bar-chart pairs"')  # charts first
        self.assertContains(page, 'class="bar-chart"')
        self.assertContains(page, "Fife: 1")  # Fife's bar, adding up to 1
        page = self.client.get(
            "/indicators/ENV04a/spending/?council=Fife&basis=cash&group=all&view=table"
        )
        self.assertNotContains(page, 'class="bar-chart pairs"')
        self.assertContains(page, "Less Road maintenance: Support services")
        # A part of the cost opens over time beside the other councils.
        self.assertContains(page, "drill=1")
        panel = self.client.get(
            "/indicators/ENV04a/spending/?council=Fife&basis=cash&group=all&drill=1"
            "&col=Adds+up+to&show=total&panel=1"
        )
        self.assertEqual(panel.context["rows"][0]["council"], "Fife")
        self.assertEqual(panel.context["rows"][0]["cells"], ["1"])
        self.assertIn("Scotland median", panel.context["footer"][-1][0])  # all councils: worked out
        group = CouncilGroup.objects.create(owner=self.user, name="Mine", councils=["Moray"])
        mine = self.client.get(
            "/indicators/ENV04a/spending/?council=Fife&basis=cash&drill=1&col=Adds+up+to"
            f"&show=total&panel=1&group=g{group.pk}"
        )
        # Only the group's spending is worked out, so there's no Scotland median.
        self.assertEqual([label for label, _ in mine.context["footer"]], ["Group median"])

    def test_a_year_the_form_stopped_asking_is_blank_not_nothing(self):
        self.load()
        CouncilSpending.objects.filter(local_authority="Fife").update(year="2023-24")
        term = {"return": "05", "service": "roads.lighting", "line": "nothing", "sign": 1}
        with patch("silver.spending.costs", return_value=[term]):
            found = spending.breakdown("ENV04a", "Fife")
        self.assertEqual((found["years"], found["sums"]), (["2023-24"], [None]))

    def test_an_indicator_without_a_breakdown_has_no_tab(self):
        self.assertNotContains(self.client.get("/indicators/CHN04/"), "/spending/")
        self.assertContains(self.client.get("/indicators/ENV04a/"), "/indicators/ENV04a/spending/")
        page = self.client.get("/indicators/CHN04/spending/")
        self.assertContains(page, "no spending breakdown")
        self.assertEqual(self.client.get("/indicators/none/spending/").status_code, 404)

    def test_an_administrator_can_accept_a_held_workbook(self):
        save(book({"Fife": roads()}))
        with self.assertLogs("silver.spending", "ERROR"):
            (held,) = spending.build_spending()
        self.assertContains(self.client.get("/data/"), "No sheet for Moray")
        self.assertContains(self.client.get("/"), "Council spending")
        url = "/data/lfr_2024-25_05/accept"
        self.user.is_staff = False
        self.user.save()
        self.client.post(url, {"build": held.pk})
        self.assertFalse(CouncilSpending.objects.exists())
        self.user.is_staff = True
        self.user.save()
        self.client.post(url, {"build": held.pk})
        self.assertEqual(amount("roads.lighting", "gross").amount, 44)
        self.assertEqual(Build.objects.first().accepted_by, self.user.username)
        self.assertEqual(spending.build_spending(), [])

    def test_power_bi_can_read_it(self):
        self.load()
        query = "$filter=measure_code eq 'gross' and service_code eq 'parking'&$select=amount"
        page = self.client.get(f"/api/odata/CouncilSpending?{query}")
        self.assertEqual([row["amount"] for row in page.json()["value"]], [77, 77])

    def test_costs_only_name_known_lines(self):
        pack = json.loads(json.dumps(PACK))
        pack["costs"]["ENV04a"][0]["line"] = "nothing"
        with self.assertRaises(packs.PackError):
            packs.validate(pack)


@override_settings(NTFY_URL="https://ntfy.example/topic")
class CostCheckTests(SignedIn, TestCase):
    """ENV04a is rebuilt as 1 on the small forms: capital of 6, less support of 5."""

    def setUp(self):
        super().setUp()
        use_small_pack()
        Indicator.objects.create(code="ENV04a", sort_code="ENV04a", title="Roads", aim="lower")

    load = PageTests.load

    def publish(self, **figures):
        """The LGBF's figures, by council, as a new version."""
        IndicatorValue.objects.all().delete()
        for council, figure in figures.items():
            IndicatorValue.objects.create(
                source_row=1, price_basis="cash", code="ENV04a", local_authority=council,
                year="2024-25", family_group="", numerator=figure, value=1,
            )  # fmt: skip
        snapshot = save(b"", "lgbf_cash")
        Build.objects.create(
            source="lgbf_cash", snapshot=snapshot, mapping_hash="", built_at=timezone.now(), ok=True
        )

    def differ(self):
        found = CostCheck.objects.get().differences
        return [(item["council"], item["rebuilt"], item["published"]) for item in found]

    def told(self):
        return [notice.body for notice in Outbox.objects.order_by("pk")]

    def test_costs_that_match_say_nothing(self):
        self.publish(Fife=1, Moray=1.4)
        self.load()
        self.assertEqual((CostCheck.objects.get().total, self.differ()), (2, []))
        self.assertEqual(self.told(), [])
        self.assertContains(self.client.get("/data/"), "all match")

    def test_only_new_differences_are_told_and_only_once(self):
        self.publish(Fife=61, Moray=1)
        self.load()
        self.assertEqual(self.differ(), [("Fife", 1, 61)])
        self.assertEqual(self.told(), [])  # one council of two, at a first check
        since = CostCheck.objects.get().differences[0]["since"]
        self.publish(Fife=61, Moray=9)
        spending.build_spending()
        self.assertEqual(self.differ(), [("Fife", 1, 61), ("Moray", 1, 9)])
        self.assertEqual(CostCheck.objects.get().differences[0]["since"], since)
        self.assertEqual(len(self.told()), 1)
        self.assertIn("1 new difference (ENV04a).", self.told()[0])
        self.assertNotIn("Moray", self.told()[0])
        self.publish(Fife=61, Moray=9)
        spending.build_spending()
        self.assertEqual(len(self.told()), 1)
        page = self.client.get("/data/")
        self.assertContains(page, "/indicators/ENV04a/spending/?council=Moray&amp;basis=cash")
        self.assertContains(page, "Most councils differ")

    def test_a_first_check_warns_if_a_whole_cost_is_wrong(self):
        self.publish(Fife=61, Moray=61)
        self.load()
        self.assertIn("Most councils differ for ENV04a", self.told()[0])

    def test_a_cost_that_can_no_longer_be_rebuilt_is_told(self):
        self.publish(Fife=1, Moray=1)
        self.load()
        CouncilSpending.objects.filter(workbook="lfr_2024-25_cr").delete()
        self.publish(Fife=1, Moray=1)
        spending.build_spending()
        self.assertEqual(CostCheck.objects.get().lost, [["ENV04a", "2024-25"]])
        self.assertIn("can't be rebuilt any more (ENV04a)", self.told()[0])
        self.assertContains(self.client.get("/data/"), "ENV04a 2024-25")

    def test_a_workbook_not_loaded_or_a_question_not_asked_is_not_a_difference(self):
        self.publish(Fife=61)
        save(both())  # without the capital form
        spending.build_spending()
        self.assertFalse(CostCheck.objects.exists())

    def test_runs_only_when_something_changed(self):
        self.publish(Fife=1)
        self.load()
        with patch.object(cost_checks, "compare") as compare:
            spending.build_spending()
        compare.assert_not_called()
