from django.test import TestCase
from django.utils import timezone

from accounts.testing import SignedIn
from core.models import CouncilGroup

from . import detail
from .models import Indicator, IndicatorValue, SourceTable, SourceValue

MEASURES = ("reviews", "concern_any", "concern", "valid")


def table() -> SourceTable:
    return SourceTable.objects.create(
        source="phs", key="phs.child_development", title="Child development at 27-30 months",
        period_kind="financial", row_count=1, built_at=timezone.now(),
        dims={"domain": {"title": "Developmental area", "values": ["speech", "vision"]}},
        measures={m: {"title": m.capitalize()} for m in MEASURES},
    )  # fmt: skip


class DetailTests(SignedIn, TestCase):
    def setUp(self):
        super().setUp()
        Indicator.objects.create(code="CHN17", title="Children meeting milestones")
        self.table = table()
        figures = {"Fife": (100, 20, 12, 3), "Moray": (50, 5, 4, 1), "Angus": (80, 8, 6, 2)}
        for council, (reviews, any_, speech, vision) in figures.items():
            IndicatorValue.objects.create(
                source_row=len(council), price_basis="cash", code="CHN17", local_authority=council,
                year="2024-25", family_group="3" if council != "Angus" else "2", value=0.8,
            )  # fmt: skip
            for period, scale in (("2024-25", 1), ("2023-24", 2)):
                for measure, value, dims in (
                    ("reviews", reviews, {}),
                    ("concern_any", any_ * scale, {}),
                    ("concern", speech, {"domain": "speech"}),
                    ("valid", reviews, {"domain": "speech"}),
                    ("concern", vision, {"domain": "vision"}),
                    ("valid", reviews, {"domain": "vision"}),
                ):
                    SourceValue.objects.create(
                        table=self.table, area=council, area_type="council", period=period,
                        measure=measure, dims=dims, value=value,
                    )  # fmt: skip

    def test_starts_with_the_rebuilds_own_share(self):
        self.assertEqual(detail.starting_measures("CHN17", self.table), ("concern_any", "reviews"))
        page = self.client.get("/indicators/CHN17/detail/?council=Fife")
        within = page.context["within"]
        self.assertEqual(len(within), 1)
        self.assertAlmostEqual(within[0]["council"], 0.2)
        self.assertAlmostEqual(within[0]["group"], (0.2 + 0.1) / 2)  # Fife and Moray, family 3
        self.assertAlmostEqual(within[0]["scotland"], 0.1)
        self.assertEqual([row["council"] for row in page.context["across"]], ["Fife", "Moray"])
        self.assertEqual(page.context["over_time"][0]["cells"][-2:], [0.4, 0.2])
        self.assertContains(page, "20.0%")
        self.assertContains(page, "Detail")

    def test_breaks_down_and_compares_the_detail(self):
        url = "/indicators/CHN17/detail/?council=Fife&measure=concern&per=valid&split=domain"
        page = self.client.get(url + "&group=all")
        self.assertEqual(page.context["columns"], ["Speech", "Vision"])
        fife = next(row for row in page.context["across"] if row["own"])
        self.assertEqual([round(cell, 2) for cell in fife["cells"]], [0.12, 0.03])
        self.assertEqual(len(page.context["across"]), 3)
        # One area at a time, with the other picked.
        page = self.client.get(url.replace("split=domain", "split=") + "&d_domain=vision")
        self.assertAlmostEqual(page.context["within"][0]["council"], 0.03)

    def test_switches_between_charts_and_tables(self):
        url = "/indicators/CHN17/detail/?council=Fife&measure=concern&per=valid&split=domain"
        page = self.client.get(url + "&col=vision")
        self.assertContains(page, 'class="dot-chart"')
        self.assertContains(page, 'class="bar-chart"')
        self.assertContains(page, "Fife: 3.0%")  # vision, as a tooltip on Fife's bar
        self.assertContains(page, "view=table")
        self.assertNotContains(page, 'class="years detail-within"')
        page = self.client.get(url + "&view=table")
        self.assertContains(page, 'class="years detail-within"')
        self.assertNotContains(page, 'class="dot-chart"')
        self.assertContains(page, 'name="view" value="table"')  # kept when choices change

    def test_compares_with_my_own_group(self):
        group = CouncilGroup.objects.create(owner=self.user, name="Mine", councils=["Angus"])
        page = self.client.get(f"/indicators/CHN17/detail/?council=Fife&group=g{group.pk}")
        self.assertEqual([row["council"] for row in page.context["across"]], ["Angus", "Fife"])

    def test_an_indicator_with_nothing_behind_it_says_so(self):
        Indicator.objects.create(code="CHN04", title="Awards")
        page = self.client.get("/indicators/CHN04/detail/")
        self.assertContains(page, "No source behind this indicator")
        self.assertNotContains(self.client.get("/indicators/CHN04/"), "/detail/")
        self.assertContains(self.client.get("/indicators/CHN17/"), "/indicators/CHN17/detail/")
