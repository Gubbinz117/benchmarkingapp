from django.test import TestCase

from silver.models import IndicatorEdit, IndicatorValue

from .models import User
from .testing import SignedIn

PASSWORD = "correct-horse-42"


class SetupTests(TestCase):
    def create(self):
        return self.client.post(
            "/setup/", {"username": "First", "password1": PASSWORD, "password2": PASSWORD}
        )

    def test_first_visit_creates_the_administrator_once(self):
        page = self.client.get("/", follow=True)
        self.assertContains(page, "Create the first account")
        IndicatorValue.objects.create(
            source_row=1, price_basis="cash", code="X1", local_authority="Fife", year="2020-21"
        )
        for code in ("X1", "GONE"):
            IndicatorEdit.objects.create(code=code, values={"committee": "Old edit"})
        self.assertRedirects(self.create(), "/")
        user = User.objects.get()
        self.assertTrue(user.is_staff)
        self.assertEqual(IndicatorEdit.objects.filter(owner=user).count(), 2)
        self.assertContains(self.client.get("/indicators/X1/properties/"), "Old edit")

        self.client.logout()
        self.assertRedirects(self.create(), "/login/")
        self.assertEqual(User.objects.count(), 1)

    def test_everything_but_health_needs_signing_in(self):
        User.objects.create_user("someone", password=PASSWORD)
        for url in ("/", "/indicators/", "/raw/", "/raw/1/file", "/clean/", "/people/"):
            self.assertRedirects(self.client.get(url), f"/login/?next={url}")
        self.assertEqual(self.client.get("/healthz").status_code, 200)
        bad = self.client.post("/login/", {"username": "someone", "password": "wrong"})
        self.assertContains(bad, "correct username and password")
        good = {"username": "someone", "password": PASSWORD, "next": "/indicators/"}
        self.assertRedirects(self.client.post("/login/", good), "/indicators/")
        self.assertRedirects(self.client.post("/logout/"), "/login/")


class PeopleTests(SignedIn, TestCase):
    def test_add_and_manage(self):
        new = {"username": "Sam", "password1": PASSWORD, "password2": PASSWORD}
        self.assertRedirects(self.client.post("/people/", new), "/people/")
        sam = User.objects.get(username="Sam")
        self.assertFalse(sam.is_staff)
        self.assertContains(self.client.post("/people/", {**new, "username": "sam"}), "already")

        url = f"/people/{sam.pk}/"
        self.client.post(url, {"action": "make-admin"})
        self.client.post(url, {"action": "turn-off"})
        sam.refresh_from_db()
        self.assertEqual((sam.is_staff, sam.is_active), (True, False))
        self.assertContains(self.client.get(url), "Turn on account")
        data = {"action": "password", "new_password1": "x", "new_password2": "x"}
        self.assertContains(self.client.post(url, data), "too short")
        data |= {"new_password1": PASSWORD + "9", "new_password2": PASSWORD + "9"}
        self.assertRedirects(self.client.post(url, data), "/people/")
        sam.refresh_from_db()
        self.assertTrue(sam.check_password(PASSWORD + "9"))

    def test_administrators_cant_lock_themselves_out(self):
        self.client.post(f"/people/{self.user.pk}/", {"action": "turn-off"})
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)

    def test_others_cant_manage_people_or_mappings(self):
        self.client.force_login(User.objects.create(username="other"))
        for url in ("/people/", f"/people/{self.user.pk}/", "/mapping/lgbf_real/"):
            for response in (self.client.get(url), self.client.post(url, {"action": "turn-off"})):
                self.assertContains(response, "Administrators only", status_code=403)
        home = self.client.get("/")
        self.assertNotContains(home, "Column mapping")
        self.assertNotContains(home, "People")
        self.assertEqual(self.client.get("/account/").status_code, 200)
