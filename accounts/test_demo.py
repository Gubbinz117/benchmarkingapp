"""The demo link (demo.py): temporary visitors, only while an administrator has it on."""

from datetime import timedelta
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone

from core.models import CouncilGroup

from . import demo
from .models import Switches, User
from .testing import SignedIn


def turn_on():
    Switches.objects.update_or_create(pk=1, defaults={"demo_open": True})


class DemoTests(TestCase):
    def setUp(self):
        User.objects.create(username="owner", is_staff=True)  # not a new install

    def visit(self):
        return self.client.post("/demo/")

    def test_it_is_off_until_an_administrator_turns_it_on(self):
        self.assertEqual(self.client.get("/demo/").status_code, 404)
        self.assertEqual(self.visit().status_code, 503)
        self.assertFalse(demo.visitors().exists())
        self.assertNotContains(self.client.get("/login/"), "Look around")
        turn_on()
        self.assertContains(self.client.get("/login/"), "Look around")
        self.assertContains(self.client.get("/demo/"), "temporary account")

    def test_a_visitor_gets_their_own_account_and_not_the_rest(self):
        turn_on()
        self.assertRedirects(self.visit(), "/", fetch_redirect_response=False)
        visitor = demo.visitors().get()
        self.assertFalse(visitor.is_staff or visitor.has_usable_password())
        self.assertContains(self.client.get("/"), "removed at")
        for page in ("/account/", "/connect/", "/account/email/", "/people/"):
            with self.subTest(page):
                self.assertIn(self.client.get(page).status_code, (403,))
        self.assertContains(self.client.get("/account/"), "Not in the demo", status_code=403)
        with override_settings(REQUIRE_TWO_STEP=True):
            self.assertEqual(self.client.get("/").status_code, 200)  # never asked to set it up

    def test_only_so_many_at_once(self):
        turn_on()
        with mock.patch.object(demo, "AT_ONCE", 1):
            self.visit()
            self.client.logout()
            page = self.visit()
        self.assertContains(page, "busy", status_code=503)
        self.assertEqual(demo.visitors().count(), 1)

    def test_a_visit_ends_and_everything_it_made_goes(self):
        turn_on()
        self.visit()
        visitor = demo.visitors().get()
        CouncilGroup.objects.create(owner=visitor, name="Mine", councils=["Fife"])
        User.objects.filter(pk=visitor.pk).update(demo_until=timezone.now() - timedelta(minutes=1))
        self.assertRedirects(self.client.get("/councils/"), "/demo/", fetch_redirect_response=False)
        self.assertEqual(demo.remove_expired(), 1)
        self.assertFalse(CouncilGroup.objects.exists())
        self.assertTrue(User.objects.filter(username="owner").exists())


class PeopleSwitchTests(SignedIn, TestCase):
    def test_turning_it_off_ends_every_visit_and_visitors_are_not_listed(self):
        self.client.post("/people/", {"action": "demo-open"})
        self.assertTrue(Switches.get().demo_open)
        User.objects.create(username="demo-abc", demo_until=timezone.now() + timedelta(hours=1))
        page = self.client.get("/people/")
        self.assertContains(page, "1 visiting now")
        self.assertNotContains(page, "demo-abc")
        self.client.post("/people/", {"action": "demo-close"})
        self.assertFalse(Switches.get().demo_open or demo.visitors().exists())
