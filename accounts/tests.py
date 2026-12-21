import os
import subprocess
import sys
import time
from io import StringIO
from unittest import mock

from allauth.mfa.models import Authenticator
from allauth.mfa.totp.internal.auth import (
    format_hotp_value,
    hotp_value,
    yield_hotp_counters_from_time,
)
from django.conf import settings
from django.core.cache import cache
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from gold.models import Notebook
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
        for url in ("/", "/indicators/", "/data/", "/raw/1/file", "/indicators/edit", "/people/"):
            self.assertRedirects(self.client.get(url), f"/login/?next={url}")
        self.assertEqual(self.client.get("/healthz").status_code, 200)
        bad = self.client.post("/login/", {"login": "someone", "password": "wrong"})
        self.assertContains(bad, "don&#x27;t match an account")
        good = {"login": "someone", "password": PASSWORD, "next": "/indicators/"}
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


def code_for(secret):
    """What an authenticator app would show now."""
    return format_hotp_value(hotp_value(secret, next(yield_hotp_counters_from_time())))


class Fresh(TestCase):
    """Limits on guessing carry over between tests otherwise."""

    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user("Sam", password=PASSWORD)

    def sign_in(self, password=PASSWORD, username="Sam", **extra):
        data = {"login": username, "password": password}
        return self.client.post("/login/", data, **extra)

    def set_up_two_step(self):
        """Set it up in the browser. Returns the app's secret and the recovery codes."""
        url = "/account/two-step/totp/activate/"
        confirm = self.client.get(url)
        self.assertRedirects(confirm, f"/account/confirm/?next={url}")
        self.assertContains(self.client.get(confirm.url), "Confirm it's you", html=False)
        page = self.client.post(confirm.url, {"password": PASSWORD}, follow=True)
        self.assertContains(page, "data:image/svg+xml")
        secret = page.context["form"].secret
        codes = self.client.post(url, {"code": code_for(secret)}, follow=True)
        self.assertContains(codes, "Recovery codes")
        cache.clear()  # forget that this code was used
        return secret, codes.context["unused_codes"]


class GuessingTests(Fresh):
    @override_settings(ALLOWED_HOSTS=["testserver"])
    def test_an_account_locks_after_five_wrong_passwords(self):
        for number in range(5):
            # A different address and made-up port each time don't help.
            where = {"REMOTE_ADDR": f"10.0.0.{number}", "HTTP_HOST": f"testserver:{number + 1}"}
            self.assertContains(self.sign_in("wrong", **where), "match an account")
        self.assertContains(self.sign_in(), "Too many failed attempts")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_an_address_locks_after_ten_names(self):
        for number in range(10):
            self.assertContains(self.sign_in(username=f"name{number}"), "match an account")
        self.assertContains(self.sign_in(), "Too many failed attempts")

    @override_settings(ALLAUTH_TRUSTED_PROXY_COUNT=1)
    def test_the_proxys_address_for_the_visitor_is_used(self):
        for number in range(10):
            # The visitor can write anything before the proxy's own entry.
            faked = f"10.9.9.{number}, 203.0.113.5"
            self.sign_in(username=f"name{number}", HTTP_X_FORWARDED_FOR=faked)
        blocked = self.sign_in(HTTP_X_FORWARDED_FOR="203.0.113.5")
        self.assertContains(blocked, "Too many failed attempts")
        self.assertRedirects(self.sign_in(HTTP_X_FORWARDED_FOR="203.0.113.6"), "/")

    def test_failures_are_logged_without_unknown_names(self):
        with self.assertLogs("accounts.adapter", "WARNING") as logs:
            self.sign_in("wrong")
            self.sign_in(username="my-secret-password")
        self.assertIn("Failed sign-in for Sam from 127.0.0.1", logs.output[0])
        self.assertNotIn("my-secret-password", logs.output[1])

    def test_turned_off_accounts_cant_sign_in(self):
        User.objects.update(is_active=False)
        self.assertContains(self.sign_in(), "match an account")


class TwoStepTests(Fresh):
    def test_signing_in_needs_the_code(self):
        self.client.force_login(self.user)
        secret, recovery = self.set_up_two_step()
        self.client.post("/logout/")

        self.assertRedirects(self.sign_in(), "/account/two-step/authenticate/")
        self.assertRedirects(self.client.get("/"), "/login/?next=/", fetch_redirect_response=False)
        bad = self.client.post("/account/two-step/authenticate/", {"code": "000000x"})
        self.assertContains(bad, "Incorrect code")
        code = code_for(secret)
        good = self.client.post("/account/two-step/authenticate/", {"code": code})
        self.assertRedirects(good, "/account/two-step/trust/")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertRedirects(self.trust("skip"), "/")

        # The same code doesn't work twice, but a recovery code works once.
        for attempt, works in ((code, False), (recovery[0], True), (recovery[0], False)):
            self.client.post("/logout/")
            self.sign_in()
            self.client.post("/account/two-step/authenticate/", {"code": attempt})
            self.trust("skip")
            self.assertEqual("_auth_user_id" in self.client.session, works)

    def trust(self, action):
        return self.client.post("/account/two-step/trust/", {"action": action})

    def remember(self):
        """Set up two-step sign-in, then sign in with a code and remember the browser."""
        self.client.force_login(self.user)
        secret, _ = self.set_up_two_step()
        self.client.post("/logout/")
        self.sign_in()
        self.client.post("/account/two-step/authenticate/", {"code": code_for(secret)})
        self.assertContains(self.client.get("/account/two-step/trust/"), "for 30 days")
        self.assertRedirects(self.trust("trust"), "/")
        self.client.post("/logout/")

    def test_a_remembered_browser_needs_only_the_password(self):
        self.remember()
        cookie = self.client.cookies["mfa_trusted"]
        self.assertEqual((cookie["max-age"], cookie["httponly"]), (30 * 24 * 60 * 60, True))
        self.sign_in(password="wrong")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertRedirects(self.sign_in(), "/")

        # Other browsers, other people and later months still need the code.
        self.client.post("/logout/")
        later = time.time() + 31 * 24 * 60 * 60
        with mock.patch("allauth.mfa.internal.flows.trust.time.time", return_value=later):
            self.assertRedirects(self.sign_in(), "/account/two-step/authenticate/")
        self.client.cookies.clear()
        self.assertRedirects(self.sign_in(), "/account/two-step/authenticate/")

    def test_a_remembered_browser_is_only_for_that_person(self):
        self.remember()
        kept = self.client.cookies["mfa_trusted"].value
        self.client.cookies.clear()
        self.user = User.objects.create_user("Alex", password=PASSWORD)
        self.client.force_login(self.user)
        self.set_up_two_step()
        self.client.post("/logout/")
        self.client.cookies["mfa_trusted"] = kept
        self.assertRedirects(self.sign_in(username="Alex"), "/account/two-step/authenticate/")

    def test_a_new_password_forgets_every_browser(self):
        self.remember()
        self.user.set_password("another-long-password-7")
        self.user.save()
        response = self.sign_in(password="another-long-password-7")
        self.assertRedirects(response, "/account/two-step/authenticate/")

    def test_codes_cant_be_guessed(self):
        self.client.force_login(self.user)
        secret, _ = self.set_up_two_step()
        self.client.post("/logout/")
        self.sign_in()
        for _ in range(5):
            self.client.post("/account/two-step/authenticate/", {"code": "no"})
        page = self.client.post("/account/two-step/authenticate/", {"code": code_for(secret)})
        self.assertContains(page, "Too many failed attempts")

    def test_cancelling_goes_back_to_the_password(self):
        self.client.force_login(self.user)
        self.set_up_two_step()
        self.client.post("/logout/")
        self.sign_in()
        self.assertRedirects(self.client.post("/logout/"), "/login/")

    @override_settings(REQUIRE_TWO_STEP=True)
    def test_when_required_nothing_else_works_first(self):
        self.client.force_login(self.user)
        for url in ("/", "/account/", "/flows/", "/account/two-step/"):
            response = self.client.get(url)
            self.assertRedirects(
                response, "/account/two-step/totp/activate/", fetch_redirect_response=False
            )
        self.assertEqual(self.client.post("/flows/", {"name": "x"}).status_code, 302)
        self.assertEqual(Notebook.objects.count(), 0)
        self.set_up_two_step()
        self.assertContains(self.client.get("/account/"), "Change phone")

    def test_an_administrator_can_reset_it(self):
        self.client.force_login(self.user)
        self.set_up_two_step()
        self.client.force_login(User.objects.create(username="boss", is_staff=True))
        self.assertContains(self.client.get("/people/"), "Two-step sign-in")
        url = f"/people/{self.user.pk}/"
        self.assertContains(self.client.get(url), "Reset two-step sign-in")
        self.client.post(url, {"action": "reset-two-step"})
        self.client.post("/logout/")
        self.assertRedirects(self.sign_in(), "/")

    def test_the_command_resets_it(self):
        self.client.force_login(self.user)
        self.set_up_two_step()
        call_command("reset_two_step", "Sam", stdout=StringIO())
        self.assertFalse(Authenticator.objects.exists())
        with self.assertRaises(CommandError):
            call_command("reset_two_step", "nobody")


class OnlineTests(TestCase):
    """The settings themselves depend on env vars, so start Python with them."""

    def settings(self, **env):
        names = ["SECURE_SSL_REDIRECT", "SESSION_COOKIE_SECURE", "CSRF_COOKIE_SECURE"]
        names += ["SECURE_HSTS_SECONDS", "REQUIRE_TWO_STEP", "TRUST_PROXY_HEADERS"]
        code = f"from config import settings as s; print(*[bool(getattr(s, n)) for n in {names}])"
        result = subprocess.run(
            [sys.executable, "-c", code],
            env={"SECRET_KEY": "x", "PATH": os.environ["PATH"], **env},
            cwd=settings.BASE_DIR,
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout.split()

    def test_one_switch_turns_everything_on(self):
        self.assertEqual(self.settings(HTTPS_ONLY="true"), ["True"] * 6)
        self.assertEqual(self.settings(), ["False"] * 6)
        self.assertEqual(self.settings(TAILSCALE="public", HTTPS_ONLY=""), ["True"] * 6)
        # Private: HTTPS and plain HTTP at home both work.
        self.assertEqual(self.settings(TAILSCALE="private"), ["False"] * 5 + ["True"])

    def test_public_without_protection_is_refused(self):
        for env in ({"TAILSCALE": "public", "HTTPS_ONLY": "false"}, {"TAILSCALE": "yes"}):
            with self.assertRaises(subprocess.CalledProcessError):
                self.settings(**env)

    @override_settings(
        SECURE_SSL_REDIRECT=True, SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https")
    )
    def test_plain_http_is_sent_to_https(self):
        page = self.client.get("/login/")
        self.assertRedirects(page, "https://testserver/login/", 301, fetch_redirect_response=False)
        self.assertEqual(self.client.get("/healthz").status_code, 200)
        User.objects.create(username="x")
        through = self.client.get("/login/", HTTP_X_FORWARDED_PROTO="https")
        self.assertEqual(through.status_code, 200)

    def test_strangers_cant_create_the_first_account(self):
        person = {"username": "First", "password1": PASSWORD, "password2": PASSWORD}
        with override_settings(HTTPS_ONLY=True, SETUP_CODE=""):
            self.assertContains(self.client.get("/setup/"), "SETUP_CODE", status_code=403)
            self.assertEqual(self.client.post("/setup/", person).status_code, 403)
        with override_settings(HTTPS_ONLY=True, SETUP_CODE="long-code"):
            bad = self.client.post("/setup/", {**person, "code": "guess"})
            self.assertContains(bad, "the setup code")
            self.assertContains(self.client.post("/setup/", person), "required")
            self.assertEqual(User.objects.count(), 0)
            good = self.client.post("/setup/", {**person, "code": "long-code"})
            self.assertEqual(good.status_code, 302)
        self.assertTrue(User.objects.get().is_staff)

    def test_pages_only_run_our_own_scripts(self):
        policy = self.client.get("/login/", follow=True)["Content-Security-Policy"]
        self.assertIn("default-src 'self'", policy)
        self.assertNotIn("script-src", policy)

    def test_there_is_no_sign_up(self):
        for url in ("/signup/", "/account/signup/", "/password/reset/", "/account/email/"):
            self.client.force_login(User.objects.get_or_create(username="x")[0])
            self.assertEqual(self.client.get(url).status_code, 404)
