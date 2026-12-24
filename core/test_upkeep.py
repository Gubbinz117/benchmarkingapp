import shutil
import sqlite3
import tempfile
from collections import namedtuple
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from unittest.mock import patch

from django.test import TestCase, override_settings

from accounts.models import Outbox, User
from accounts.testing import SignedIn

from . import upkeep
from .models import Backup

Usage = namedtuple("Usage", "total used free")
GB = upkeep.GB


class UpkeepTests(SignedIn, TestCase):
    """Real backups, made by the real script from a small database in its own folder."""

    def setUp(self):
        super().setUp()
        self.data, self.drive = (Path(tempfile.mkdtemp()) for _ in range(2))
        for folder in (self.data, self.drive):
            self.addCleanup(shutil.rmtree, folder)
        with sqlite3.connect(self.data / "app.sqlite3") as database:
            database.execute("PRAGMA journal_mode=WAL")
            database.execute("CREATE TABLE note (words)")
            database.execute("INSERT INTO note VALUES ('kept')")
        database.close()
        settings = override_settings(
            DATA_DIR=self.data, BACKUP_DIR=str(self.drive), NTFY_URL="https://ntfy.example/topic"
        )
        settings.enable()
        self.addCleanup(settings.disable)
        environment = patch.dict(
            "os.environ",
            {"BACKUP_DIR": str(self.drive), "BACKUP_NAME": "app", "BACKUP_DAILY_KEEP": "3"},
        )
        environment.start()
        self.addCleanup(environment.stop)
        quiet = patch.object(upkeep, "logger")
        quiet.start()
        self.addCleanup(quiet.stop)

    def mark(self):
        (self.drive / ".devenv-backups").touch()

    def notices(self):
        return list(Outbox.objects.order_by("id").values_list("subject", flat=True))

    def test_a_nightly_copy_goes_to_the_drive_and_old_ones_go(self):
        self.mark()
        daily = self.drive / "app" / "daily"
        daily.mkdir(parents=True)
        for day in range(1, 6):
            (daily / f"app-2020010{day}T020000Z.sqlite3").touch()
        update = self.drive / "app" / "app-20200101T020000Z.sqlite3"
        update.touch()
        (daily / "app-20200106T020000Z.sqlite3.part").touch()  # cut off
        record = upkeep.back_up()
        self.assertTrue(record.ok, record.detail)
        self.assertTrue(record.on_drive)
        names = sorted(path.name for path in daily.iterdir())
        self.assertEqual(
            names[:2], ["app-20200104T020000Z.sqlite3", "app-20200105T020000Z.sqlite3"]
        )
        self.assertEqual(len(names), 3)
        self.assertTrue(update.exists())  # those made at updates are counted apart
        with sqlite3.connect(daily / names[2]) as copied:
            self.assertEqual(copied.execute("SELECT words FROM note").fetchone(), ("kept",))
        copied.close()

    def test_without_the_drive_it_stays_here_and_says_so_once(self):
        upkeep.look_after()
        record = Backup.objects.get()
        self.assertTrue(record.ok, record.detail)
        self.assertFalse(record.on_drive)
        self.assertEqual(len(list((self.data / "backups" / "daily").iterdir())), 1)
        upkeep.look_after()
        self.assertEqual(self.notices(), ["The backup drive isn't there"])
        self.assertContains(self.client.get("/data/"), "Backup drive missing")
        self.mark()  # back again, so a later problem is a new one
        upkeep.look_after()
        Outbox.objects.all().delete()  # sent: a notice still waiting isn't queued twice
        (self.drive / ".devenv-backups").unlink()
        upkeep.look_after()
        self.assertEqual(self.notices(), ["The backup drive isn't there"])
        self.assertEqual(Backup.objects.count(), 1)

    def test_a_failure_is_recorded_told_once_and_leaves_no_half_copy(self):
        self.mark()
        (self.data / "app.sqlite3").write_bytes(b"not a database" * 500)
        for _ in range(2):
            upkeep.look_after()
        record = Backup.objects.get()  # the next try is an hour later
        self.assertFalse(record.ok)
        self.assertIn("not a database", record.detail)
        self.assertEqual(self.notices(), ["The nightly backup failed"])
        self.assertEqual(list((self.drive / "app" / "daily").iterdir()), [])
        self.assertContains(self.client.get("/data/"), "not a database")

    def test_low_space_is_told_once_with_no_paths(self):
        self.mark()
        Backup.objects.create(started_at=datetime.now(UTC), ok=True)
        with patch.object(upkeep.shutil, "disk_usage", return_value=Usage(228 * GB, 0, 12 * GB)):
            upkeep.look_after()
            upkeep.look_after()
            self.assertContains(self.client.get("/data/"), "Running low", count=2)
        self.assertEqual(
            self.notices(),
            ["The app's disk is running low", "The backup drive is running low"],
        )
        self.assertNotIn(str(self.data), Outbox.objects.first().body)
        with patch.object(upkeep.shutil, "disk_usage", return_value=Usage(10 * GB, 0, 2 * GB)):
            self.assertFalse(upkeep.disk("Small", self.data).low)  # 20% of a small disk is fine

    def test_when_a_backup_is_due(self):
        now = datetime(2026, 12, 21, 12, tzinfo=UTC)
        self.assertTrue(upkeep.backup_due(now))
        for hours, ok, due in (
            (1, True, False),
            (11, True, True),
            (0.5, False, False),
            (2, False, True),
        ):
            Backup.objects.all().delete()
            Backup.objects.create(started_at=now - timedelta(hours=hours), ok=ok)
            with override_settings(BACKUP_TIME=time(2)):
                self.assertIs(upkeep.backup_due(now), due, (hours, ok))
        with override_settings(BACKUP_DAILY=False):
            self.assertFalse(upkeep.backup_due(now))

    def test_only_administrators_see_it(self):
        self.assertContains(self.client.get("/data/"), "Backups and space")
        self.client.force_login(User.objects.create(username="someone"))
        self.assertNotContains(self.client.get("/data/"), "Backups and space")
