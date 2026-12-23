"""Search everywhere: councils, topics, indicators, tables and figures, and your own things."""

from django.test import TestCase

from accounts.models import User
from accounts.testing import SignedIn
from core.models import CouncilGroup
from gold.models import Notebook
from silver.models import Indicator, SourceTable


class SearchTests(SignedIn, TestCase):
    def setUp(self):
        super().setUp()
        self.user.council = "Fife"
        self.user.save()
        Indicator.objects.create(
            code="HSN1b", title="Gross rent arrears as a percentage of rent due",
            sort_code="HSN 01b", service_area="Housing Services",
        )  # fmt: skip
        SourceTable.objects.create(
            source="shr", key="shr.charter", title="Charter returns", about="", dims={},
            measures={
                "arrears": {"title": "Rent arrears at year end", "unit": "pounds"},
                "kind": {"title": "Rent kind", "unit": "text"},
            },
            row_count=1,
        )  # fmt: skip

    def test_finds_everything_by_any_words_in_any_order(self):
        page = self.client.get("/search/?q=arrears+rent")
        self.assertContains(page, "/indicators/HSN1b/")
        self.assertContains(page, "Rent arrears at year end")
        self.assertNotContains(page, "Rent kind")  # text columns aren't figures
        # A table's figures open on their card, in the person's own council's topic.
        self.assertContains(page, "/councils/Fife/?topic=housing-services#shrcharter")
        self.assertContains(self.client.get("/search/?q=fif"), 'href="/councils/Fife/"')
        self.assertContains(self.client.get("/search/?q=housing"), "?topic=housing-services")
        self.assertContains(self.client.get("/search/?q=nothing+like+this"), "Nothing matches")

    def test_the_list_under_the_box_and_only_your_own_things(self):
        Notebook.objects.create(owner=self.user, name="Rent model", flow={})
        other = User.objects.create(username="other")
        CouncilGroup.objects.create(owner=other, name="Rent neighbours", councils=["Fife", "Angus"])
        panel = self.client.get("/search/?q=rent&panel=1")
        self.assertContains(panel, "Your flow")
        self.assertNotContains(panel, "Rent neighbours")  # someone else's
        self.assertNotContains(panel, "<html")  # the list alone
        self.assertContains(panel, "All results for")

    def test_the_box_is_on_every_page(self):
        self.assertContains(self.client.get("/"), 'id="search-q"')


class BackLinkTests(SignedIn, TestCase):
    def test_back_to_the_council_page_that_led_here_and_only_from_this_app(self):
        Indicator.objects.create(code="X1", title="Cost", sort_code="X 1", service_area="Housing")
        came = "http://testserver/councils/Fife/?topic=housing-services&c=1"
        page = self.client.get("/indicators/X1/", HTTP_REFERER=came)
        self.assertContains(page, 'href="/councils/Fife/?topic=housing-services&amp;c=1"')
        self.assertContains(page, "Back to Fife, Housing services")
        self.assertContains(page, 'class="crumbs"')  # Indicators › Housing › X 1
        self.assertContains(page, "?area=Housing")
        elsewhere = self.client.get("/indicators/X1/", HTTP_REFERER="https://elsewhere.example/")
        self.assertNotContains(elsewhere, "Back to")
        tab = "http://testserver/indicators/X1/properties/"
        self.assertNotContains(self.client.get("/indicators/X1/", HTTP_REFERER=tab), "Back to")


class OwnCouncilTests(SignedIn, TestCase):
    def test_a_link_to_a_topic_opens_it_for_your_council_and_you_can_change_it(self):
        from silver.models import IndicatorValue

        self.user.council = "Fife"
        self.user.save()
        response = self.client.get("/councils/?topic=housing-services")
        self.assertEqual(response.headers["Location"], "/councils/Fife/?topic=housing-services")
        Indicator.objects.create(code="X1", title="Cost", sort_code="X 1")
        IndicatorValue.objects.create(
            source_row=1, code="X1", local_authority="Angus", year="2024-25", price_basis="real",
            value=1,
        )  # fmt: skip
        response = self.client.post(
            "/council", {"council": "Angus", "back": "/councils/Angus/?topic=x"}
        )
        self.assertEqual(response.headers["Location"], "/councils/Angus/?topic=x")
        self.user.refresh_from_db()
        self.assertEqual(self.user.council, "Angus")
        response = self.client.post("/council", {"council": "Fife", "back": "//elsewhere.example"})
        self.assertEqual(response.headers["Location"], "/")


class SavedViewTests(SignedIn, TestCase):
    def test_save_a_view_and_find_it_in_the_menu_and_only_your_own(self):
        from core.models import SavedView

        address = "/councils/Fife/?topic=housing-services&c=1#shrcharter"
        response = self.client.post("/views/save", {"name": "Fife rents", "address": address})
        self.assertEqual(response.headers["Location"], address)
        self.assertContains(self.client.get("/"), f'href="{address.replace("&", "&amp;")}"')
        for bad in ("https://elsewhere.example/", "//elsewhere.example/x", "/\\elsewhere"):
            self.client.post("/views/save", {"name": "Bad", "address": bad})
        self.assertEqual(SavedView.objects.count(), 1)
        item = SavedView.objects.get()
        self.client.post("/views/", {"pk": item.pk, "action": "rename", "name": "Rents"})
        item.refresh_from_db()
        self.assertEqual(item.name, "Rents")
        other = User.objects.create(username="other")
        self.client.force_login(other)
        self.assertNotContains(self.client.get("/"), "Rents")
        self.assertEqual(
            self.client.post("/views/", {"pk": item.pk, "action": "delete"}).status_code, 404
        )
        self.client.force_login(self.user)
        self.client.post("/views/", {"pk": item.pk, "action": "delete"})
        self.assertFalse(SavedView.objects.exists())


class HealthTests(SignedIn, TestCase):
    def test_administrators_alone_see_the_apps_health(self):
        page = self.client.get("/health/")  # signed in as an administrator
        for title in ("Sources", "Storage and backups", "Jobs", "People and messages"):
            self.assertContains(page, title)
        self.assertContains(page, 'href="/health/"')
        self.client.force_login(User.objects.create(username="someone"))
        self.assertEqual(self.client.get("/health/").status_code, 403)
        self.assertNotContains(self.client.get("/"), 'href="/health/"')
