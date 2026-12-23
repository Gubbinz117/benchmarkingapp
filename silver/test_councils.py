"""The council pages, My groups and the data map (the user's "council first" layout)."""

from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from accounts.models import User
from accounts.testing import SignedIn
from core.linechart import line_chart
from core.models import CouncilGroup

from . import compare
from . import enrich as enrich_module
from .enrich import enrich_stale
from .models import (
    CostCheck,
    CouncilSpending,
    IndicatorInfo,
    IndicatorMetadata,
    IndicatorValue,
    SourceCheck,
    SourceTable,
    SourceValue,
)

KNOWN = {"Fife", "Angus", "Falkirk", "Moray"}
FIGURES = {
    ("Fife", "2023-24"): 10,
    ("Fife", "2024-25"): 12,
    ("Angus", "2024-25"): 8,
    ("Falkirk", "2023-24"): 4,
    ("Falkirk", "2024-25"): 6,
    ("Moray", "2024-25"): 20,
}


class CompareTests(SimpleTestCase):
    def test_a_choice_keeps_only_what_exists_and_at_most_five(self):
        groups = {3: (3, "Neighbours", ["Angus", "Falkirk"])}
        tokens = ["scotland", "g3", "g9", "cAngus", "cNowhere", "cFife", "cAngus"]
        choice = compare.Choice.read(tokens, groups, KNOWN, "Fife")
        self.assertEqual(choice.tokens(), ["scotland", "g3", "cAngus"])  # not itself, nor twice
        many = compare.Choice.read(
            [f"c{n}" for n in sorted(KNOWN)] * 3, {}, KNOWN | {"A", "B", "C", "D"}, "Nowhere"
        )
        self.assertLessEqual(len(many.councils), compare.MOST)

    def test_series_say_what_they_are(self):
        groups = {3: (3, "Neighbours", ["Angus", "Falkirk"])}
        choice = compare.Choice.read(["scotland", "g3", "cMoray"], groups, KNOWN, "Fife")
        keys = ["2023-24", "2024-25"]
        found = compare.series("Fife", keys, FIGURES, choice)
        self.assertEqual(
            [s.label for s in found],
            ["Fife", "Scotland, median of 2 to 4", "Neighbours, median of 1 to 2", "Moray"],
        )
        self.assertEqual(found[1].values, [7, 10])  # medians of every council with a figure
        self.assertEqual(found[2].values, [4, 7])
        published = compare.series("Fife", keys, FIGURES, choice, ("Scotland (LGBF)", [9, 11]))
        self.assertEqual((published[1].label, published[1].values), ("Scotland (LGBF)", [9, 11]))

    def test_a_range_of_years(self):
        keys = ["2019-20", "2020", "2021-22", "2023-24"]
        self.assertEqual(compare.within(keys, 2020, 2022), ["2020", "2021-22"])
        self.assertEqual(compare.within(keys, None, None), keys)


class ChartTests(SimpleTestCase):
    def test_lines_are_named_and_escaped_and_empty_without_figures(self):
        series = [
            compare.Series("Fife", "council", [1.0, None, 3.0]),
            compare.Series("<b>Mine</b>", "group", [2.0, 2.5, 2.0]),
        ]
        svg = line_chart(["2022-23", "2023-24", "2024-25"], series, str, "#,##0", "Cost")
        self.assertIn('role="img"', svg)
        self.assertIn("Line chart of Cost, 2022-23 to 2024-25", svg)
        self.assertNotIn("<b>", svg)
        self.assertIn("&lt;b&gt;Mine", svg)
        self.assertEqual(svg.count('class="line"'), 1)  # Fife's gap leaves one point on its own
        self.assertEqual(svg.count('class="dot"'), 2)  # where each line ends
        # The family group's range as a band, and the dashed years, as in the condensed report
        svg = line_chart(
            ["2022-23", "2023-24", "2024-25"], series, str, "#,##0", "Cost",
            band=[(0.5, 4.0), (1.0, 5.0), (1.5, 6.0)], band_label="Family group 2, range",
            dashed={2},
        )  # fmt: skip
        self.assertIn('<path class="band"', svg)
        self.assertIn("Family group 2, range 1.5 to 6.0", svg)
        self.assertIn('class="dashed"', svg)
        nothing = [compare.Series("Fife", "council", [None])]
        self.assertEqual(line_chart(["2024-25"], nothing, str, "#,##0", "Cost"), "")


class PageTests(SignedIn, TestCase):
    @classmethod
    def setUpTestData(cls):
        IndicatorInfo.objects.create(
            source_row=1,
            code="CHN01",
            title="Cost per pupil",
            ranking_type="Ascending",
            number_format="£#,##0",
            service_area="Children's Services",
        )
        IndicatorMetadata.objects.create(
            source_row=1, code="CHN01", reporting_period="Financial Year"
        )
        for (council, year), value in FIGURES.items():
            for basis in ("real", "cash"):
                IndicatorValue.objects.create(
                    source_row=1,
                    price_basis=basis,
                    code="CHN01",
                    local_authority=council,
                    year=year,
                    family_group="2",
                    value=value,
                    scotland_value=9.5,
                    family_value=8.5,
                )
        for council, amount in (("Fife", 100.0), ("Angus", 50.0)):
            CouncilSpending.objects.create(
                workbook="lfr_2024-25_01",
                local_authority=council,
                year="2024-25",
                service_area="Education",
                service_code="all",
                service="All education",
                measure_code="net",
                measure="Net expenditure",
                unit="thousand",
                amount=amount,
                comparable_amount=amount,
                real_amount=amount,
                real_comparable_amount=amount,
                service_is_total=True,
                measure_is_total=True,
            )
        table = SourceTable.objects.create(
            source="shr",
            key="shr.charter",
            title="Charter returns",
            about="About it",
            dims={},
            measures={
                "arrears": {"title": "Rent arrears", "unit": "pounds"},
                "type": {"title": "Landlord type", "unit": "text"},
            },
            row_count=2,
        )
        for area, kind, value in (("Fife", "council", 5.0), ("Scotland", "scotland", 7.0)):
            SourceValue.objects.create(
                table=table,
                area=area,
                area_type=kind,
                period="2024-25",
                lgbf_year="2024-25",
                measure="arrears",
                dims={},
                value=value,
            )

    def setUp(self):
        super().setUp()
        with patch.object(enrich_module, "logger"):
            enrich_stale()

    def test_councils_opens_their_own_council(self):
        self.user.council = "Angus"
        self.user.save()
        self.assertRedirects(
            self.client.get("/councils/"), "/councils/Angus/", fetch_redirect_response=False
        )
        self.assertEqual(self.client.get("/councils/Nowhere/").status_code, 404)

    def test_every_topic_shows_its_figures_with_what_they_are(self):
        page = self.client.get(
            "/councils/Fife/?topic=childrens-services&c=1&with=scotland&with=family"
        )
        self.assertContains(page, "Cost per pupil")
        # Medians, not the LGBF's averages (user's request).
        self.assertContains(page, "Scotland, median of 2 to 4")
        self.assertContains(page, "Family group 2, lowest to highest")
        self.assertContains(page, "£6 to £20")  # its range in 2024-25: Falkirk to Moray
        self.assertContains(page, "Family group 2, median of 2 to 4")
        scotland = page.context["sections"][0]["rows"][1][0]
        self.assertEqual(scotland.values, [7, 10])  # not the LGBF's average, 9.5
        self.assertContains(page, 'class="chart"', count=1)
        self.assertContains(page, "£12")
        spending = self.client.get("/councils/Fife/?topic=spending")
        self.assertContains(spending, "All education: Net expenditure")
        self.assertContains(spending, "Scotland, median of 2")
        # Every source's tables are in their topic, each labelled, with a filter by source.
        sources = self.client.get("/councils/Fife/?topic=housing-services")
        self.assertContains(sources, "Rent arrears")
        self.assertNotContains(sources, "Landlord type")  # text isn't charted
        self.assertContains(sources, "Scotland, median of 1")  # not the regulator's average
        self.assertContains(sources, 'title="Scottish Housing Regulator">Housing Regulator</span>')
        self.assertNotContains(self.client.get("/councils/Fife/"), ">Other sources<")
        older = self.client.get("/councils/Fife/?topic=sources&table=shr.charter")
        self.assertContains(older, "Rent arrears")  # an older link still finds its table
        children = self.client.get("/councils/Fife/?topic=childrens-services&source=lgbf")
        self.assertContains(children, "Cost per pupil")
        self.assertContains(self.client.get("/councils/Fife/"), "Cost per pupil")  # overview

    def test_where_other_sources_differ_it_says_so_beside_the_lgbfs_figure(self):
        from django.utils import timezone

        SourceCheck.objects.create(
            source="shr",
            checked_at=timezone.now(),
            differences=[{"indicator": "CHN01", "field": "numerator", "year": "2024-25",
                          "council": "Fife", "source": 11.5, "lgbf": 12}],
        )  # fmt: skip
        CostCheck.objects.create(
            key="k",
            checked_at=timezone.now(),
            compared={},
            lost=[],
            differences=[{"code": "CHN01", "year": "2023-24", "council": "Fife",
                          "rebuilt": 900.0, "published": 1000.0}],
        )  # fmt: skip
        page = self.client.get("/councils/Fife/?topic=childrens-services")
        self.assertContains(page, "Other sources differ from the LGBF here (2)")
        self.assertContains(
            page, "Scottish Housing Regulator&#x27;s figures give a numerator of 11.5"
        )
        self.assertContains(page, "add up to £900 thousand; the LGBF&#x27;s cost is £1,000")
        self.assertContains(page, "£12")  # the LGBF's figure stays
        results = self.client.get("/indicators/CHN01/?year=2024-25")
        self.assertContains(results, "Another source differs", count=1)
        self.assertNotContains(
            self.client.get("/councils/Angus/?topic=childrens-services"), "differ from the LGBF"
        )

    def test_spending_per_person_divides_by_that_years_population(self):
        page = "/councils/Fife/?topic=spending&per=head&basis=cash&c=1&with=scotland"
        self.assertContains(self.client.get(page), "Population isn&#x27;t loaded yet")
        people = SourceTable.objects.create(source="nrs", key="nrs.population", title="People")
        for council, count in (("Fife", 200), ("Angus", 100)):
            SourceValue.objects.create(
                table=people,
                area=council,
                area_type="council",
                period="2024",
                lgbf_year="2024-25",
                measure="people",
                value=count,
                dims={"sex": "Persons", "age": "All ages"},
            )
        from .council_views import per_head

        found, unit = per_head({("Fife", "2024-25"): 100.0, ("Fife", "2023-24"): 9.0}, "£000")
        self.assertEqual((found, unit), ({("Fife", "2024-25"): 500.0}, "£ per person"))
        self.assertEqual(per_head({("Fife", "2024-25"): 4}, "Number")[1], "per 1,000 people")
        answer = self.client.get(page)
        self.assertContains(answer, "per person")
        self.assertNotContains(answer, "Population isn&#x27;t loaded yet")

    def test_counts_of_many_landlords_are_added_up_and_averages_are_not(self):
        stock = SourceTable.objects.create(
            source="shr", key="shr.stock", title="Homes by council area", about="x",
            dims={"landlord": {"title": "Landlord", "values": [], "totals": []}},
            measures={"homes": {"title": "Homes", "unit": "count"},
                      "rent": {"title": "Average rent", "unit": "pounds"}},
        )  # fmt: skip
        logs = SourceTable.objects.create(
            source="shr", key="shr.corrections", title="Corrections log", about="x",
            dims={"line": {"title": "Line in the file", "values": [], "totals": []}},
            measures={"old_value": {"title": "Old value", "unit": "number"}},
        )  # fmt: skip
        SourceValue.objects.create(table=logs, area="Fife", area_type="council",
                                   period="2024-25", measure="old_value", value=1,
                                   dims={"line": "1"})  # fmt: skip
        for landlord, homes, rent in (("Fife Council", 26512, 90.5), ("Kingdom HA", 4539, 99.5)):
            for measure, value in (("homes", homes), ("rent", rent)):
                SourceValue.objects.create(table=stock, area="Fife", area_type="council",
                                           period="2024-25", measure=measure, value=value,
                                           dims={"landlord": landlord})  # fmt: skip
        url = "/councils/Fife/?topic=housing-services&shr.stock.measure="
        page = self.client.get(url + "homes")
        self.assertContains(page, "All, added up (2)")
        self.assertContains(page, "31,051")  # both landlords' homes
        one = self.client.get(url + "homes&shr.stock.landlord=Kingdom+HA")
        self.assertContains(one, "4,539")
        rent = self.client.get(url + "rent")
        self.assertNotContains(rent, "added up")  # averages can't be added
        self.assertNotContains(page, "Corrections log")  # a list, not figures over time
        # A figure opens over time beside the other councils, as its card shows it: added up.
        link = page.context["sections"][-1]["rows"][0][1][-1][1]
        self.assertIn("drill=shr.stock", link)
        panel = self.client.get("/councils/Fife/" + link + "&panel=1")
        self.assertEqual(panel.context["rows"][0]["cells"], ["31,051"])
        self.assertIn("Landlord: All, added up (2)", panel.context["subtitle"])

    def test_a_monthly_table_shows_each_march_or_every_month(self):
        table = SourceTable.objects.create(
            source="nomis", key="nomis.claimants", title="People claiming", about="x",
            period_kind="month", measures={"claimants": {"title": "Claimants", "unit": "count"}},
            dims={"age": {"title": "Age", "values": [], "totals": ["16 and over"]}},
        )  # fmt: skip
        for year in range(2023, 2027):
            for month in range(1, 13):
                SourceValue.objects.create(table=table, area="Fife", area_type="council",
                                           period=f"{year}-{month:02d}", measure="claimants",
                                           value=year * 10 + month,
                                           dims={"age": "16 and over"})  # fmt: skip
        url = "/councils/Fife/?topic=economic-development"
        march = self.client.get(url)
        self.assertContains(march, "March each year, as the LGBF")
        self.assertContains(march, "March 2026")
        self.assertNotContains(march, "April 2026")
        every = self.client.get(url + "&nomis.claimants.months=all")
        self.assertContains(every, "Dec 2026")
        self.assertContains(every, "Dec 2025")  # the same month a year before
        self.assertNotContains(every, "Nov 2025")
        since = self.client.get(url + "&nomis.claimants.months=all&from=2023")
        self.assertContains(since, "Jan 2023")

    def test_a_yearly_release_dated_by_month_shows_each_release_and_its_first_value(self):
        table = SourceTable.objects.create(
            source="ofcom", key="ofcom.mobile", title="Mobile coverage", about="x",
            period_kind="month", measures={"coverage": {"title": "Coverage, %", "unit": "percent"}},
            dims={"service": {"title": "Service", "values": ["2G", "4G"], "totals": [],
                              "first": "4G"}},
        )  # fmt: skip
        for period, value in (("2022-09", 3.0), ("2025-07", 1.6)):
            for service, more in (("2G", 50), ("4G", 0)):
                SourceValue.objects.create(table=table, area="Fife", area_type="council",
                                           period=period, measure="coverage", value=value + more,
                                           dims={"service": service})  # fmt: skip
        page = self.client.get("/councils/Fife/?topic=economic-development")
        self.assertContains(page, "September 2022")
        self.assertContains(page, "July 2025")
        self.assertNotContains(page, "March each year")
        self.assertContains(page, "1.6")  # 4G first, not 2G's 51.6
        self.assertNotContains(page, "51.6")

    def test_counts_with_a_first_value_are_never_added_up_and_keep_the_rules_order(self):
        table = SourceTable.objects.create(
            source="sds", key="sds.age_counts", title="Participation by age", about="x",
            period_kind="calendar", measures={"people": {"title": "People", "unit": "count"}},
            dims={"group": {"title": "Age", "values": ["16 to 19", "16", "17"], "totals": [],
                            "first": "16 to 19"}},
        )  # fmt: skip
        for group, value in (("16 to 19", 300), ("16", 110), ("17", 190)):
            SourceValue.objects.create(table=table, area="Fife", area_type="council",
                                       period="2026", measure="people", value=value,
                                       dims={"group": group})  # fmt: skip
        page = self.client.get("/councils/Fife/?topic=childrens-services").content.decode()
        self.assertNotIn("added up", page)
        self.assertNotIn("600", page)
        self.assertIn(">300<", page.replace(" ", ""))
        self.assertLess(page.index(">16 to 19<"), page.index(">16<"))

    def test_counts_added_up_with_a_part_suppressed_give_no_figure(self):
        table = SourceTable.objects.create(
            source="sch", key="sch.exclusions_by_english_cases", title="Cases by English",
            about="x", period_kind="academic",
            measures={"value": {"title": "Cases", "unit": "count"}},
            dims={"english": {"title": "Level of English", "values": ["Fluent", "Competent"],
                              "totals": []}},
        )  # fmt: skip
        for period, fluent in (("2022-23", None), ("2024-25", 41.0)):
            for english, value in (("Fluent", fluent), ("Competent", 0.0)):
                SourceValue.objects.create(table=table, area="Fife", area_type="council",
                                           period=period, lgbf_year=period, measure="value",
                                           value=value, flag="" if value is not None else "c",
                                           dims={"english": english})  # fmt: skip
        page = self.client.get("/councils/Fife/?topic=childrens-services").content.decode()
        page = page.replace(" ", "")
        self.assertIn("added up", page.replace("added", "added "))
        self.assertIn(">41<", page)
        self.assertIn('--cols:1"', page)  # 2022-23 left out: Fluent hidden, so no total

    def test_the_overview_leads_to_the_councils_topics(self):
        self.user.council = "Fife"
        self.user.save()
        page = self.client.get("/")
        self.assertContains(page, 'href="/councils/Fife/?topic=childrens-services"')
        self.assertContains(page, 'href="/councils/Fife/?topic=spending"')
        # Each figure opens over time beside the other councils, here and on the council page.
        self.assertContains(page, "/indicators/CHN01/drill/?council=Fife&amp;basis=real")
        overview = self.client.get("/councils/Fife/?topic=overview")
        self.assertContains(overview, "/indicators/CHN01/drill/?council=Fife&amp;basis=real")

    def test_a_spending_figure_opens_over_time_beside_the_other_councils(self):
        page = self.client.get("/councils/Fife/?topic=spending&basis=real")
        link = page.context["sections"][0]["rows"][0][1][-1][1]
        self.assertIn("drill=spending", link)
        panel = self.client.get("/councils/Fife/" + link + "&panel=1")
        rows = panel.context["rows"]  # the family group, those without a figure last
        self.assertEqual([row["council"] for row in rows[:2]], ["Fife", "Angus"])
        self.assertEqual([row["rank"] for row in rows], [1, 2, "", ""])
        self.assertEqual(rows[0]["cells"][-1], "100")
        self.assertIn("Local Financial Returns, Education", panel.context["subtitle"])
        self.assertContains(panel, "Every council in")  # and a map of them (user's pick)
        self.assertContains(panel, 'data-name="Fife" stroke="#21152b"')

    def test_comparisons_are_remembered_and_added_from_a_list(self):
        self.client.get("/councils/Fife/?topic=childrens-services&c=1&with=cAngus")
        page = self.client.get("/councils/Falkirk/?topic=childrens-services")
        self.assertEqual(page.context["choice"].tokens(), ["cAngus"])
        page = self.client.get("/councils/Falkirk/?add=cMoray")
        self.assertEqual(page.context["choice"].tokens(), ["cAngus", "cMoray"])
        page = self.client.get("/councils/Falkirk/?from=2024&to=2024&topic=childrens-services")
        self.assertEqual([h for h, _ in page.context["sections"][0]["heads"]], ["2024-25"])

    def test_the_address_holds_the_whole_view_for_deep_links(self):
        # Choices remembered from before go into the address, so a copied link shows the same.
        self.client.get("/councils/Fife/?topic=childrens-services&c=1&with=cAngus&basis=cash")
        page = self.client.get("/councils/Falkirk/?topic=childrens-services&from=2024&add=cMoray")
        address = page.context["address"]
        self.assertTrue(address.startswith("/councils/Falkirk/?topic=childrens-services"))
        for part in ("with=cAngus", "with=cMoray", "basis=cash", "from=2024", "c=1"):
            self.assertIn(part, address)
        self.assertNotIn("add=", address)  # added once, kept in with
        self.assertContains(page, f'data-address="{address.replace("&", "&amp;")}"')
        again = self.client.get(address)
        self.assertEqual(again.context["choice"].tokens(), ["cAngus", "cMoray"])
        # Each card has its own id and a button to copy a link to it.
        self.assertContains(page, 'id="chn01"')
        self.assertContains(page, 'href="#chn01" data-copy-link')
        # Council spending keeps the return, service and line it chose.
        spending = self.client.get("/councils/Fife/?topic=spending")
        for part in ("area=", "service=", "measure="):
            self.assertIn(part, spending.context["address"])
        # A card's own filters stay; the panel's own (drill.js) never go in twice.
        card = self.client.get("/councils/Fife/?topic=housing-services&t1_measure=x&open=/x")
        self.assertIn("t1_measure=x", card.context["address"])
        self.assertNotIn("open=", card.context["address"])

    def test_source_cards_are_read_ahead_and_kept_until_the_table_is_built_again(self):
        from django.core.cache import cache

        from . import council_views

        cache.clear()
        self.assertEqual(council_views.warm_cards(), SourceTable.objects.count())
        self.assertEqual(council_views.warm_cards(), 0)  # nothing new since
        with patch.object(council_views, "read_figures") as read:
            page = self.client.get("/councils/Fife/?topic=housing-services")
        read.assert_not_called()  # every council's page uses the figures read ahead
        self.assertContains(page, "Rent arrears")

    def test_the_overview_profiles_the_council(self):
        page = self.client.get("/councils/Fife/")
        self.assertContains(page, "Best in its family group")
        self.assertContains(page, "Gap to family median")
        self.assertContains(page, 'id="i-chn01"')
        item = next(i for i in page.context["results"] if i["indicator"].code == "CHN01")
        self.assertIsNotNone(item["trend"])
        self.assertIn("unusual", item)

    def test_any_card_downloads_as_numbers_with_its_source(self):
        page = self.client.get("/councils/Fife/?topic=childrens-services&c=1&with=scotland")
        self.assertContains(page, "&amp;download=chn01&amp;as=csv")
        self.assertContains(page, 'data-picture="copy"')
        csv = self.client.get(
            "/councils/Fife/?topic=childrens-services&c=1&with=scotland&download=chn01&as=csv"
        )
        self.assertEqual(csv["Content-Type"], "text/csv; charset=utf-8")
        text = csv.content.decode("utf-8-sig")
        self.assertIn("Cost per pupil", text)
        self.assertIn("Fife,10.0,12.0", text)  # numbers, not formatted text
        self.assertIn("Local Government Benchmarking Framework", text)
        self.assertIn("Open Government Licence", text)
        xlsx = self.client.get(
            "/councils/Fife/?topic=childrens-services&c=1&with=scotland&download=chn01&as=xlsx"
        )
        self.assertTrue(xlsx.content.startswith(b"PK"))
        missing = "/councils/Fife/?topic=childrens-services&download=nothing"
        self.assertEqual(self.client.get(missing).status_code, 404)

    def test_other_sources_counts_and_money_per_person(self):
        people = SourceTable.objects.create(
            source="nrs", key="nrs.population", title="Population", dims={}, row_count=1,
            measures={"people": {"title": "People", "unit": "count"}},
        )  # fmt: skip
        SourceValue.objects.create(
            table=people, area="Fife", area_type="council", period="2024", lgbf_year="2024-25",
            measure="people", dims={"sex": "Persons", "age": "All ages"}, value=100,
        )  # fmt: skip
        page = self.client.get("/councils/Fife/?topic=housing-services&per=head&source=shr")
        self.assertContains(page, "Charter returns, per person")
        self.assertContains(page, "£ per person")
        card = next(i for i in page.context["sections"] if i["source"] == "shr")
        self.assertAlmostEqual(card["rows"][0][0].values[-1], 0.05)  # £5 for 100 people
        self.assertTrue(page.context["per_able"])

    def test_groups_are_their_owners_alone(self):
        response = self.client.post("/groups/", {"name": "Neighbours", "councils": ["Fife"]})
        self.assertContains(response, "at least two councils", status_code=400)
        self.assertFalse(CouncilGroup.objects.exists())
        back = "/councils/Fife/?topic=childrens-services"
        response = self.client.post(
            "/groups/",
            {
                "name": "<i>Neighbours</i>",
                "councils": ["Angus", "Falkirk", "Nowhere"],
                "back": back,
            },
        )
        group = CouncilGroup.objects.get()
        self.assertEqual(group.councils, ["Angus", "Falkirk"])
        self.assertRedirects(response, f"{back}&add=g{group.pk}", fetch_redirect_response=False)
        page = self.client.get(f"{back}&add=g{group.pk}")
        self.assertContains(page, "&lt;i&gt;Neighbours&lt;/i&gt;, median of")
        self.assertNotContains(page, "<i>Neighbours</i>")
        other = User.objects.create(username="other")
        self.client.force_login(other)
        self.assertEqual(self.client.get(f"/groups/{group.pk}/").status_code, 404)
        self.assertEqual(self.client.post(f"/groups/{group.pk}/delete").status_code, 404)
        page = self.client.get(f"/councils/Fife/?c=1&with=g{group.pk}")
        self.assertEqual(page.context["choice"].groups, [])  # someone else's group is ignored
        self.client.force_login(self.user)
        self.client.post(f"/groups/{group.pk}/delete")
        self.assertFalse(CouncilGroup.objects.exists())

    def test_going_back_only_to_this_apps_council_pages(self):
        response = self.client.post(
            "/groups/",
            {"name": "Two", "councils": ["Angus", "Fife"], "back": "https://elsewhere.example/"},
        )
        self.assertRedirects(response, "/groups/", fetch_redirect_response=False)

    def test_the_data_map_draws_every_table_and_lists_it(self):
        page = self.client.get("/map/")
        self.assertContains(page, 'class="diagram"')
        self.assertContains(page, "Charter returns")
        self.assertContains(
            page, '<th scope="row"><a href="/councils/?topic=housing-services#shrcharter">'
        )
        self.assertContains(page, "Council spending")
        self.assertContains(page, "Councils, Periods")
        # Each table has an id, in the drawing and the list, for a link to it.
        self.assertContains(
            page, '<g class="table" id="t-scottish-housing-regulator-charter-returns">'
        )
        self.assertContains(page, 'id="list-t-scottish-housing-regulator-charter-returns"')
