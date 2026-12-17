from unittest.mock import patch

from django.test import TestCase, override_settings

from accounts.testing import SignedIn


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
        for url in ("/", "/indicators/", "/notebooks/", "/raw/", "/clean/", "/mapping/lgbf_real/"):
            page = self.client.get(url)
            self.assertContains(page, f'href="{url}" aria-current="page"')
