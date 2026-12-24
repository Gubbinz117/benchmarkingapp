"""Logs say enough to find why something failed, and never hold personal data or secrets."""

import io
import json
import logging
import smtplib
import time
import urllib.error
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

from accounts.outbox import why_unsent
from config.logs import Role
from silver import collector_api
from silver.github import GitHubError, github_said


class LogTests(SimpleTestCase):
    def test_each_line_says_when_how_serious_which_process_and_where(self):
        handler = logging.getLogger().handlers[0]
        record = logging.LogRecord("silver.datasets", logging.ERROR, "", 0, "Broke", None, None)
        Role().filter(record)
        line = handler.formatter.format(record)
        self.assertRegex(
            line, r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+ ERROR \[\w+\] silver.datasets: Broke$"
        )

    def test_why_a_message_wasnt_sent_never_names_the_address(self):
        refused = smtplib.SMTPRecipientsRefused({"someone@example.org": (550, b"No such user")})
        self.assertNotIn("someone", why_unsent(refused))
        self.assertIn("refused an address", why_unsent(refused))
        self.assertEqual(
            why_unsent(smtplib.SMTPAuthenticationError(535, b"Bad login")),
            "SMTPAuthenticationError: 535 Bad login",
        )
        self.assertEqual(why_unsent(urllib.error.URLError("timed out")), "URLError: timed out")
        http = urllib.error.HTTPError(
            "https://ntfy.example/secret-topic", 403, "Forbidden", {}, None
        )
        self.assertEqual(why_unsent(http), "HTTP 403 Forbidden")

    def test_githubs_own_words_are_kept(self):
        body = json.dumps({"message": "Validation Failed", "errors": [{"code": "already_exists"}]})
        error = urllib.error.HTTPError("u", 422, "x", {}, io.BytesIO(body.encode()))
        said = github_said(error)
        self.assertIn("Validation Failed", said)
        self.assertIn("already_exists", said)
        self.assertEqual(
            str(GitHubError(422, "POST release", said)),
            f"GitHub answered 422 to POST release: {said}",
        )


@override_settings(COLLECTOR_KEY="k" * 43)
class CollectorRefusalTests(TestCase):
    def test_each_refusal_is_logged_with_its_reason_and_never_the_key(self):
        make = RequestFactory()
        with self.assertLogs("silver.collector_api", "WARNING") as logs:
            for when in ("1", str(time.time())):
                request = make.get("/api/review", HTTP_X_TIME=when, HTTP_X_SIGNATURE="nope")
                self.assertFalse(collector_api.allowed(request))
        self.assertIn("its time is '1'", logs.output[0])
        self.assertIn("wrong signature", logs.output[1])
        self.assertNotIn("k" * 10, "".join(logs.output))

    def test_no_answer_says_why(self):
        with (
            patch(
                "urllib.request.OpenerDirector.open", side_effect=urllib.error.URLError("refused")
            ),
            self.settings(COLLECTOR_URL="http://collector.example:8000"),
            self.assertLogs("silver.collector_api", "WARNING") as logs,
            self.assertRaises(collector_api.CollectorError),
        ):
            collector_api.call()
        self.assertIn("URLError: refused", logs.output[0])
