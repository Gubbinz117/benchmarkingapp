"""The button that checks for new files now."""

from unittest.mock import patch

from django.test import TestCase, override_settings

from accounts.models import User
from accounts.testing import SignedIn
from bronze import public
from bronze.models import Check
from core import updates
from core.management.commands import run_scheduler
from core.models import UpdateRequest


class CheckNowTests(SignedIn, TestCase):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create(username="boss", is_staff=True)

    def ask(self, **data):
        self.client.force_login(self.admin)
        return self.client.post("/data/check", data)

    def schedule(self, **ingest):
        """One turn of the scheduler."""
        ingest = ingest or {"return_value": []}
        with (
            patch.object(run_scheduler, "ingest", **ingest) as files,
            patch.object(run_scheduler.lfr, "ingest") as spending,
            patch.object(run_scheduler.lfr, "due", return_value=False),
            patch.object(run_scheduler.public, "ingest") as public,
            patch.object(run_scheduler.public, "due", return_value=[]),
            patch.object(run_scheduler, "due_sources", return_value=[]),
            patch.object(run_scheduler.upkeep, "look_after"),
            patch.object(run_scheduler.packs, "update_all") as rules,
            patch.object(run_scheduler, "logger"),
            patch.object(run_scheduler.Command, "wait", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            run_scheduler.Command().handle()
        self.public = public
        return files, spending, rules

    def test_an_administrator_asks_and_the_scheduler_checks_everything(self):
        self.assertRedirects(self.ask(), "/data/")
        page = self.client.get("/data/")
        self.assertContains(page, "Checking for new files")
        self.assertContains(page, "core/checking")
        self.assertTrue(self.client.get("/data/check/status").json()["active"])
        self.ask()
        self.assertEqual(UpdateRequest.objects.count(), 1)  # not while one waits

        files, spending, rules = self.schedule()
        files.assert_called_once_with(run_scheduler.SOURCES)
        spending.assert_called_once_with()
        # every other source too, when asked
        self.assertEqual([c.args[0] for c in self.public.call_args_list], list(public.SOURCES))
        rules.assert_called_once_with(fetch=True)
        self.assertFalse(self.client.get("/data/check/status").json()["active"])
        self.assertContains(self.client.get("/data/"), "by boss. Nothing new.")
        self.assertFalse(self.schedule()[0].called)  # only once
        self.ask()
        self.assertIsNotNone(updates.waiting())

    @override_settings(HISTORY_REPO="owner/repo")
    def test_historic_files_are_fetched_only_when_asked(self):
        self.ask(kind="history")
        self.assertContains(self.client.get("/data/"), "Getting historic files")
        with patch.object(
            run_scheduler.history, "fetch", return_value=(True, "3 historic files added.")
        ) as fetch:
            files, spending, _ = self.schedule()
            fetch.assert_called_once_with()
            self.assertFalse(files.called or spending.called)
            self.assertContains(self.client.get("/data/"), "3 historic files added.")
            self.schedule()
            fetch.assert_called_once_with()
        self.ask(kind="history")
        with patch.object(run_scheduler.history, "fetch", return_value=(False, "Broken.")):
            self.schedule()
        self.assertContains(self.client.get("/data/"), "Failed")
        with override_settings(HISTORY_REPO=""):
            self.assertNotContains(self.client.get("/data/"), "Get historic files")

    def test_it_says_what_went_wrong(self):
        def broken(due):
            for source in due:
                Check.objects.create(
                    source=source.key, checked_at=updates.timezone.now(), outcome="failed"
                )

        self.ask()
        self.schedule(side_effect=broken)
        self.assertContains(self.client.get("/data/"), "Some files couldn&#x27;t be checked")
        self.ask()
        self.schedule(side_effect=OSError("disk"))
        self.assertContains(self.client.get("/data/"), "finish. The app")
        self.assertIsNone(updates.waiting())

    def test_one_interrupted_by_a_restart_is_not_repeated(self):
        self.ask()
        updates.start(updates.waiting())
        self.assertFalse(self.schedule()[0].called)
        self.assertFalse(UpdateRequest.objects.get().ok)

    def test_only_administrators_can(self):
        self.client.force_login(User.objects.create(username="someone"))
        self.assertNotContains(self.client.get("/data/"), "Check for new files now")
        self.assertEqual(self.client.post("/data/check").status_code, 403)
        self.assertEqual(self.client.get("/data/check/status").status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get("/data/check").status_code, 405)
        self.assertFalse(UpdateRequest.objects.exists())
