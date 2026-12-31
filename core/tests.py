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
        for url in ("/", "/indicators/", "/flows/", "/reports/", "/data/"):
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


class ThemeTests(SignedIn, TestCase):
    """Each person's look (core/themes.py): the standard look adds nothing, text stays readable."""

    def test_standard_look_adds_nothing(self):
        from core import themes

        self.assertEqual((themes.css({}), themes.body_class({})), ("", ""))
        page = self.client.get("/")
        self.assertContains(page, '<html lang="en">')
        self.assertContains(page, '<style id="theme"></style>')

    def test_only_known_choices_are_kept(self):
        from core import themes

        wild = {"style": "<script>", "accent": "red; } body { display: none", "font": "Comic",
                "mode": "dark", "extra": "x"}  # fmt: skip
        cleaned = themes.clean(wild)
        self.assertEqual(cleaned, {**themes.DEFAULT, "mode": "dark"})
        self.assertEqual(themes.clean({"accent": "#0F6CBD"})["accent"], "#0f6cbd")

    def test_every_accent_reads(self):
        from core import themes

        pairs = [("fg", "bg-card"), ("fg", "bg-page"), ("fg-2", "bg-card"), ("fg-3", "bg-card"),
                 ("link", "bg-card"), ("on-brand", "brand"), ("brand-fg", "brand-bg"),
                 ("side-fg", "side"), ("fg", "bg-head")]  # fmt: skip
        for accent in [*themes.ACCENTS, "#ffff00", "#ffffff", "#000000", "#00ffcc"]:
            for background in themes.SURFACES:
                for dark in (False, True):
                    colours = themes.palette(accent, background, dark)
                    for ink, under in pairs:
                        found = themes.contrast(colours[ink], colours[under])
                        self.assertGreaterEqual(found, 4.5, (accent, background, dark, ink, under))

    def test_choosing_a_look(self):
        url = "/appearance/"
        self.assertContains(self.client.get(url), "Neo-brutalist")
        form = {"style": "editorial", "mode": "dark", "accent": "own", "own_accent": "#0F6CBD",
                "heading": "slab", "size": "large"}  # fmt: skip
        answer = self.client.post(url, form, headers={"Accept": "application/json"}).json()
        self.assertEqual(answer["class"], "style-editorial side-light")
        self.assertIn("color-scheme: dark", answer["css"])
        self.assertIn("Rockwell", answer["css"])
        self.assertIn("font-size: 112.5%", answer["css"])
        self.user.refresh_from_db()
        self.assertEqual(self.user.theme["accent"], "#0f6cbd")
        self.assertNotIn("background", self.user.theme)  # only what differs is kept
        page = self.client.get("/")
        self.assertContains(page, '<html lang="en" class="style-editorial side-light">')
        self.assertRedirects(self.client.post(url, {"reset": "1"}), url)
        self.user.refresh_from_db()
        self.assertEqual(self.user.theme, {})
