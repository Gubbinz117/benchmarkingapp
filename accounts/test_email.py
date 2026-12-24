import re
import time
from unittest.mock import patch

from allauth.account.models import EmailAddress
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings

from . import outbox, views
from .models import AccountRequest, Outbox, Switches, User

PASSWORD = "correct-horse-42"
EMAIL = {
    "EMAIL_ENABLED": True,
    "EMAIL_HOST": "smtp.example.org",
    "EMAIL_FROM": "app@example.org",
    "APP_URL": "https://bench.example.org",
}


def sent():
    """Emails waiting in the outbox, as (to, subject, body)."""
    return [(item.to, item.subject, item.body) for item in Outbox.objects.filter(kind="email")]


def links(body: str) -> list[str]:
    return re.findall(r"https://bench\.example\.org(/\S+)", body)


class AskTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = User.objects.create(username="admin", is_staff=True)

    def ask(self, **changes):
        # The form must have been open for a few seconds, as a person would take.
        with patch("django.core.signing.time.time", return_value=time.time() - 60):
            page = self.client.get("/account/ask/")
        started = re.search(r'name="started" value="([^"]+)"', page.content.decode()).group(1)
        data = {
            "username": "newcomer",
            "email": "new@example.org",
            "password1": PASSWORD,
            "password2": PASSWORD,
            "note": "Fife Council <b>analyst</b>",
            "started": started,
        }
        return self.client.post("/account/ask/", data | changes)

    def test_closed_unless_an_administrator_opens_it(self):
        self.assertEqual(self.client.get("/account/ask/").status_code, 404)
        self.assertNotContains(self.client.get("/login/"), "Ask for one")
        Switches.objects.update_or_create(pk=1, defaults={"requests_open": True})
        self.assertContains(self.client.get("/login/"), "Ask for one")

    def test_request_without_email_then_approval(self):
        Switches.objects.update_or_create(pk=1, defaults={"requests_open": True})
        self.assertContains(self.ask(), "An administrator needs to approve this")
        item = AccountRequest.objects.get()
        self.assertNotEqual(item.password, PASSWORD)
        self.assertFalse(User.objects.filter(username="newcomer").exists())
        # Waiting: the right password says so, a wrong one says nothing more.
        waiting = self.client.post("/login/", {"login": "newcomer", "password": PASSWORD})
        self.assertContains(waiting, "still waiting")
        wrong = self.client.post("/login/", {"login": "newcomer", "password": "not-it-at-all"})
        self.assertNotContains(wrong, "still waiting")
        # Someone else can't take the name meanwhile.
        self.assertContains(self.ask(username="NewComer"), "taken")
        self.client.force_login(self.admin)
        people = self.client.get("/people/")
        self.assertContains(people, "Fife Council &lt;b&gt;analyst&lt;/b&gt;")
        self.assertContains(self.client.get("/"), '1<span class="hidden"> waiting')
        self.client.post(f"/people/requests/{item.pk}/", {"action": "approve"})
        person = User.objects.get(username="newcomer")
        self.assertFalse(person.is_staff)
        self.assertTrue(person.check_password(PASSWORD))
        self.assertFalse(AccountRequest.objects.exists())

    def test_bots_and_floods_are_turned_away(self):
        Switches.objects.update_or_create(pk=1, defaults={"requests_open": True})
        self.assertContains(self.ask(website="http://spam"), "Something went wrong")
        self.assertContains(self.ask(started="made-up"), "Something went wrong")
        with patch("django.core.signing.time.time", return_value=time.time()):
            page = self.client.get("/account/ask/")
        quick = re.search(r'name="started" value="([^"]+)"', page.content.decode()).group(1)
        self.assertContains(self.ask(started=quick), "Something went wrong")
        self.assertContains(self.ask(note="x" * 301), "at most 300")
        for number in range(3):
            self.ask(username=f"person{number}")
        self.assertContains(self.ask(username="fourth"), "Too many requests from here")
        self.assertEqual(AccountRequest.objects.count(), 3)

    def test_declining_and_clean_up(self):
        Switches.objects.update_or_create(pk=1, defaults={"requests_open": True})
        self.ask()
        item = AccountRequest.objects.get()
        self.client.force_login(self.admin)
        self.client.post(f"/people/requests/{item.pk}/", {"action": "decline"})
        self.assertFalse(AccountRequest.objects.exists())
        self.assertFalse(User.objects.filter(username="newcomer").exists())
        old = AccountRequest.objects.create(username="old", password="x")
        AccountRequest.objects.filter(pk=old.pk).update(
            created_at=old.created_at.replace(year=2000)
        )
        self.assertEqual(views.clean_up_requests(), 1)

    def test_only_administrators_decide(self):
        Switches.objects.update_or_create(pk=1, defaults={"requests_open": True})
        self.ask()
        item = AccountRequest.objects.get()
        self.client.force_login(User.objects.create(username="someone"))
        self.assertEqual(
            self.client.post(f"/people/requests/{item.pk}/", {"action": "approve"}).status_code, 403
        )
        self.assertEqual(self.client.post("/people/", {"action": "open"}).status_code, 403)

    @override_settings(**EMAIL)
    def test_with_email_the_address_is_confirmed_first(self):
        Switches.objects.update_or_create(pk=1, defaults={"requests_open": True})
        self.admin.email = "admin@example.org"
        self.admin.save()
        self.assertContains(self.ask(), "Check your email")
        self.assertIsNone(AccountRequest.objects.get().confirmed_at)
        self.assertEqual(
            self.client.post("/login/", {"login": "newcomer", "password": PASSWORD}).status_code,
            200,
        )
        ((to, subject, body),) = sent()
        self.assertEqual(
            (to, subject), ("new@example.org", "Benchmarking App: Confirm your email address")
        )
        Outbox.objects.all().delete()
        self.assertContains(self.client.get(links(body)[0]), "Thanks for confirming")
        self.assertIsNotNone(AccountRequest.objects.get().confirmed_at)
        ((to, subject, body),) = sent()  # administrators hear, without names
        self.assertEqual(to, "admin@example.org")
        self.assertNotIn("newcomer", subject + body)
        self.assertEqual(self.client.get("/account/ask/confirm/bad/").status_code, 400)
        # Someone who already has an account is told so, and nobody else learns it.
        Outbox.objects.all().delete()
        self.assertContains(
            self.ask(username="again", email="ADMIN@example.org"), "Check your email"
        )
        self.assertEqual(sent()[0][1], "Benchmarking App: You already have an account")
        self.client.force_login(self.admin)
        self.client.post(
            f"/people/requests/{AccountRequest.objects.get().pk}/", {"action": "approve"}
        )
        person = User.objects.get(username="newcomer")
        self.assertEqual(person.email, "new@example.org")
        self.assertTrue(EmailAddress.objects.get(user=person).verified)


@override_settings(**EMAIL)
class EmailTests(TestCase):
    def setUp(self):
        cache.clear()
        self.person = User.objects.create(username="someone")
        self.person.set_password(PASSWORD)
        self.person.save()

    def test_adding_an_address_needs_the_password_and_the_link(self):
        self.client.force_login(self.person)
        self.assertRedirects(self.client.get("/"), "/account/email/")  # asked once
        self.assertEqual(self.client.get("/").status_code, 200)
        wrong = self.client.post("/account/email/", {"email": "me@example.org", "password": "nope"})
        self.assertContains(wrong, "isn&#x27;t your password")
        self.client.post("/account/email/", {"email": "me@example.org", "password": PASSWORD})
        self.person.refresh_from_db()
        self.assertEqual(self.person.email, "")  # not until it's confirmed
        ((to, _, body),) = sent()
        self.client.logout()
        self.assertContains(self.client.get(links(body)[0]), "Email address confirmed")
        self.person.refresh_from_db()
        self.assertEqual(self.person.email, "me@example.org")
        # Changing it again tells the old address.
        self.client.force_login(self.person)
        Outbox.objects.all().delete()
        self.client.post("/account/email/", {"email": "new@example.org", "password": PASSWORD})
        self.client.get(links(sent()[0][2])[0])
        self.assertEqual(
            sent()[-1][:2], ("me@example.org", "Benchmarking App: Your email address changed")
        )
        self.assertEqual(self.client.get("/account/email/confirm/forged/").status_code, 400)

    def test_password_reset_by_email(self):
        self.person.email = "me@example.org"
        self.person.save()
        EmailAddress.objects.create(
            user=self.person, email="me@example.org", verified=True, primary=True
        )
        self.assertContains(self.client.get("/login/"), "Forgotten your password?")
        # The link comes from APP_URL, never the address the visit used.
        answer = self.client.post(
            "/account/reset/", {"email": "me@example.org"}, HTTP_HOST="localhost"
        )
        self.assertEqual(answer.status_code, 302)
        self.client.post("/account/reset/", {"email": "nobody@example.org"})
        ((to, subject, body),) = sent()  # nothing for an unknown address
        self.assertEqual(to, "me@example.org")
        self.assertNotIn("localhost", body)
        page = self.client.get(links(body)[0], follow=True)
        self.assertContains(page, "Choose a new password")
        new = "a-different-horse-77"
        done = self.client.post(
            page.redirect_chain[-1][0] if page.redirect_chain else links(body)[0],
            {"password1": new, "password2": new},
            follow=True,
        )
        self.assertContains(done, "Password changed")
        self.person.refresh_from_db()
        self.assertTrue(self.person.check_password(new))
        # Signing in with the email address works too.
        answer = self.client.post("/login/", {"login": "me@example.org", "password": new})
        self.assertEqual(
            answer.status_code,
            302,
            re.findall(
                r'class="message danger"[^<]*>([^<]*)|<small class="error">([^<]*)',
                answer.content.decode(),
            ),
        )

    @override_settings(EMAIL_ENABLED=False)
    def test_without_email_there_are_no_reset_pages(self):
        self.assertEqual(self.client.get("/account/reset/").status_code, 404)
        self.assertNotContains(self.client.get("/login/"), "Forgotten your password?</a>")
        self.client.force_login(self.person)
        self.assertEqual(self.client.get("/").status_code, 200)  # not asked for an address

    def test_sending_retries_and_never_logs_addresses(self):
        outbox.queue_email("me@example.org", "Hello", "Body")
        with patch.object(
            outbox,
            "smtp",
            return_value=mail.get_connection("django.core.mail.backends.locmem.EmailBackend"),
        ):
            self.assertEqual(outbox.send_waiting(), 1)
        self.assertEqual(mail.outbox[0].to, ["me@example.org"])
        self.assertFalse(Outbox.objects.exists())
        outbox.queue_email("me@example.org", "Hello", "Body")
        with (
            patch.object(outbox, "smtp", side_effect=OSError("down")),
            self.assertLogs("accounts.outbox") as logs,
        ):
            self.assertEqual(outbox.send_waiting(), 0)
        self.assertNotIn("me@example.org", "".join(logs.output))
        self.assertEqual(Outbox.objects.get().attempts, 1)

    @override_settings(NTFY_URL="https://ntfy.example/topic", NTFY_TOKEN="")
    def test_ntfy_notices(self):
        outbox.notify("Someone has asked for an account", "Approve or decline it on People.")
        with patch("urllib.request.urlopen") as opened:
            self.assertEqual(outbox.send_waiting(), 1)
        request = opened.call_args.args[0]
        self.assertEqual(request.full_url, "https://ntfy.example/topic")
        self.assertEqual(request.data, b"Approve or decline it on People.")

    @override_settings(NTFY_URL="https://ntfy.example/topic", NTFY_TOKEN="")
    def test_the_same_notice_waiting_goes_once(self):
        for _ in range(3):
            outbox.notify("Can't share SWF history", "See the collector's log.")
        outbox.notify("Can't share SHS history", "See the collector's log.")
        self.assertEqual(Outbox.objects.count(), 2)
        Outbox.objects.create(kind="ntfy", subject="Can't share SHS history",
                              body="See the collector's log.")  # queued before merging  # fmt: skip
        with patch("urllib.request.urlopen"):
            self.assertEqual(outbox.send_waiting(), 2)
        self.assertEqual(Outbox.objects.count(), 0)
