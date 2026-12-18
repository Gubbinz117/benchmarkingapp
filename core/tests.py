from unittest.mock import patch

from django.test import TestCase, override_settings

from accounts.models import User
from accounts.testing import SignedIn
from silver.models import Indicator, IndicatorValue


@override_settings(
    APP_VERSION="9.8.7",
    STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}},
)
class PageTests(SignedIn, TestCase):
    def test_home_shows_version(self):
        self.assertContains(self.client.get("/"), "Version 9.8.7")

    def test_health_reports_version(self):
        response = self.client.get("/healthz")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "version": "9.8.7", "database": "ok"})

    def test_health_fails_when_database_is_down(self):
        with patch("core.views.database_ok", return_value=False):
            self.assertEqual(self.client.get("/healthz").status_code, 503)

    def test_every_page_opens_before_any_data_arrives(self):
        for url in ("/", "/indicators/", "/notebooks/", "/reports/", "/data/"):
            page = self.client.get(url)
            self.assertContains(page, f'href="{url}" aria-current="page"')
        self.assertRedirects(self.client.get("/clean/"), "/data/")
        self.assertEqual(self.client.get("/mapping/lgbf_real/").status_code, 200)

    def test_overview_shows_the_chosen_councils_results(self):
        Indicator.objects.create(code="X1", title="Cost", aim="lower", sort_code="X 1")
        Indicator.objects.create(code="X2", title="Not published", sort_code="X 2")
        for council, rank, gain in (("Angus", 1, 0.5), ("Fife", 4, -0.5)):
            for basis in ("real", "cash"):
                IndicatorValue.objects.create(
                    source_row=1,
                    price_basis=basis,
                    code="X1",
                    local_authority=council,
                    year="2023-24",
                    value=2,
                    scot_rank=rank,
                    scot_count=4,
                    previous_aim_change=gain,
                    is_latest=True,
                )
        self.assertNotContains(self.client.get("/"), "All indicators")
        self.client.post("/council", {"council": "Nowhere"})
        self.assertEqual(User.objects.get().council, "")
        for council, groups in (("Angus", ["top", "better"]), ("Fife", ["bottom", "worse"])):
            self.assertRedirects(self.client.post("/council", {"council": council}), "/")
            results = self.client.get("/").context["results"]
            self.assertEqual([item["groups"] for item in results], [groups])
        self.assertContains(self.client.get("/indicators/X1/"), 'class="mine"', count=1)
        self.assertContains(self.client.get("/council-map.svg?council=Fife"), "#ffffff")
