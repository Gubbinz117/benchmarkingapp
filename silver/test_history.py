"""Shared history: what the collector adds to GitHub, and how a new install starts from it."""

import gzip
import json
import tempfile
import urllib.error
from datetime import timedelta
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.db import transaction
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import Outbox
from bronze import history, lfr, public
from bronze import ingest as ingest_module
from bronze.models import Check, Snapshot
from bronze.sources import HOST, SOURCES
from core.management.commands import run_scheduler

from . import packs, share, spending
from .build import build_stale
from .github import GitHub, GitHubError
from .models import CouncilSpending, IndicatorValue
from .test_spending import both, more_support, use_small_pack
from .tests import COLUMNS, setUpModule, with_value  # noqa: F401


def as_file(row) -> bytes:
    return f"{','.join(COLUMNS)}\n{','.join(row)}\n".encode()


REAL_V1, REAL_V2, REAL_V3 = (as_file(with_value(value)) for value in ("1", "1.5", "9"))


class FakeReleases(GitHub):
    """GitHub's releases, for one history. Any other call is an error."""

    def __init__(self):
        super().__init__("owner/repo", "a-token")
        self.release, self.files, self.next_id, self.broken = None, {}, 1, False
        self.faults = set()  # names whose next upload fails half way, as GitHub's 503 did

    def listed(self):
        address = "https://github.com/owner/repo/releases/download/history-lgbf/"
        return [
            {
                "id": number,
                "name": name,
                "browser_download_url": address + name,
                "digest": f"sha256:{packs.digest(content)}",
            }
            for name, (number, content) in self.files.items()
        ]

    def call(self, method, path, data=None):
        path, _, query = path.partition("?")
        match method, path.split("/"):
            case "GET", ["releases", "tags", tag] if tag.startswith("history-"):
                if self.release is None or self.release["tag_name"] != tag:
                    raise GitHubError(404, path)
                return self.release
            case "POST", ["releases"]:
                assert data["make_latest"] == "false"
                assert data["tag_name"].startswith("history-")
                assert (
                    "Open Government Licence" in data["body"] or "publisher's terms" in data["body"]
                )
                self.release = {"id": 7, "tag_name": data["tag_name"]}
                return self.release
            case "GET", ["releases", "7", "assets"]:
                page = int(query.rsplit("=", 1)[1])
                return self.listed()[(page - 1) * 100 : page * 100]
            case "DELETE", ["releases", "assets", number]:
                self.files = {k: v for k, v in self.files.items() if v[0] != int(number)}
                return None
        raise AssertionError(f"The collector may not do this: {method} {path}")

    def send(self, method, address, what, body, kind="json"):
        assert method == "POST"
        assert address.startswith("https://uploads.github.com/repos/owner/repo/releases/7/assets?")
        name = address.rsplit("=", 1)[1]
        assert name not in self.files
        if self.broken and name.startswith("index-"):
            raise GitHubError(502, what)
        if name in self.faults:
            self.faults.discard(name)
            self.files[name] = (self.next_id, body[:3])  # a half file, left behind
            self.next_id += 1
            raise GitHubError(503, what)
        self.files[name] = (self.next_id, body)
        self.next_id += 1

    def download(self, url, limit=0):
        """What the app gets, without a token."""
        if "/releases/tags/" in url:
            if self.release is None or not url.endswith(self.release["tag_name"]):
                raise urllib.error.HTTPError(url, 404, "Not found", {}, None)
            return json.dumps(self.release).encode()
        if "/assets?" in url:
            return json.dumps(self.call("GET", url.split("/owner/repo/")[1])).encode()
        return self.files[url.rsplit("/", 1)[1]][1]

    def index(self):
        return json.loads(self.files[history.newest_index(self.files)][1])


@override_settings(HISTORY_REPO="owner/repo", NTFY_URL="https://ntfy.example/topic")
class HistoryTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.github = FakeReleases()
        for change in (
            override_settings(DATA_DIR=folder.name),
            patch.object(packs, "github", self.github.download),
            patch.object(share, "PAUSE", 0),
        ):
            self.enterContext(change)

    def test_the_scheduler_loads_it_before_todays_files(self):
        self.shared(REAL_V1)
        order = []
        with (
            patch.object(
                run_scheduler, "ingest", lambda due: order.append(Snapshot.objects.count())
            ),
            patch.object(run_scheduler.upkeep, "look_after"),
            patch.object(run_scheduler.packs, "update_all"),
            patch.object(run_scheduler.lfr, "due", return_value=False),
            patch.object(run_scheduler.public, "due", return_value=[]),  # never the internet
            patch.object(run_scheduler.time, "sleep", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            call_command("run_scheduler")
        self.assertEqual(order, [1])

    def save(self, content, days):
        snapshot, _ = ingest_module.save_version(
            SOURCES[0], content, url=f"https://{HOST}/f.csv", modified="then",
            now=timezone.now() - timedelta(days=days),
        )  # fmt: skip
        return snapshot

    def shared(self, *contents):
        """What the collector shared, seen from a new install."""
        before = transaction.savepoint()  # saved files can't be deleted, only never saved
        for days, content in zip(range(len(contents), 0, -1), contents, strict=True):
            self.save(content, days)
        added = share.publish(self.github, "lgbf")
        transaction.savepoint_rollback(before)
        return added

    def test_a_new_install_starts_with_every_version_and_its_amendments(self):
        self.assertEqual(self.shared(REAL_V1, REAL_V2), 2)
        self.assertTrue(history.start("lgbf"))
        first, second = Snapshot.objects.order_by("pk")
        self.assertEqual(gzip.decompress(first.original.content), REAL_V1)
        self.assertLess(first.ingested_at, second.ingested_at)
        self.assertEqual((first.rows.count(), second.rows.count() > 0), (0, True))
        self.assertIn("From the shared history", Check.objects.first().detail)
        build_stale()
        (amended,) = IndicatorValue.objects.get().amendments
        self.assertEqual(amended["changes"], {"value": {"from": 1.0, "to": 1.5}})
        self.assertFalse(history.start("lgbf"))  # only once

    def test_only_new_versions_are_added(self):
        self.save(REAL_V1, 3)
        self.assertEqual(share.publish(self.github, "lgbf"), 1)
        self.assertEqual(share.publish(self.github, "lgbf"), 0)
        self.save(REAL_V2, 2)
        self.save(REAL_V1, 1)  # going back is a change too
        self.assertEqual(share.publish(self.github, "lgbf"), 2)
        self.assertEqual(len(self.github.index()["versions"]), 3)
        self.assertIn("index-2.json", self.github.files)

    def test_a_collector_set_up_again_carries_on(self):
        self.shared(REAL_V1)
        self.save(REAL_V1, 0)
        self.assertEqual(share.publish(self.github, "lgbf"), 0)
        self.save(REAL_V2, 0)
        self.assertEqual(share.publish(self.github, "lgbf"), 1)
        self.assertEqual(len(self.github.index()["versions"]), 2)

    def test_an_interrupted_upload_is_finished_next_time(self):
        self.save(REAL_V1, 1)
        self.github.broken = True
        with self.assertRaises(GitHubError), patch("silver.github.WAIT", 0):
            share.publish(self.github, "lgbf")
        self.assertEqual(history.newest_index(self.github.files), "")
        self.github.broken = False
        first = dict(self.github.files)
        self.assertEqual(share.publish(self.github, "lgbf"), 1)
        for name, content in first.items():
            self.assertEqual(self.github.files[name], content)  # not sent twice
        self.assertEqual(len(self.github.files), 2)

    def test_a_passing_fault_is_tried_again_without_the_half_file(self):
        self.save(REAL_V1, 1)
        name = share.unshared("lgbf", [])[0][1]["file"]
        self.github.faults = {name, "index-1.json"}
        with patch("silver.github.WAIT", 0):
            self.assertEqual(share.publish(self.github, "lgbf"), 1)
        self.assertEqual(len(self.github.files), 2)
        self.assertGreater(len(self.github.files[name][1]), 3)  # the whole file
        self.assertEqual(len(self.github.index()["versions"]), 1)

    def test_old_indexes_go_but_never_a_file(self):
        self.save(REAL_V1, 9)
        share.publish(self.github, "lgbf")
        for days in range(8, 3, -1):
            self.save(REAL_V2 if days % 2 == 0 else REAL_V1, days)
            share.publish(self.github, "lgbf")
        names = [name for name in self.github.files if name.startswith("index-")]
        self.assertEqual(names, ["index-4.json", "index-5.json", "index-6.json"])
        self.assertEqual(len(self.github.files), 3 + 6)
        with self.assertRaises(ValueError):
            self.github.remove_asset({"id": 1, "name": "benchmarkingapp.zip"})
        with self.assertRaises(ValueError):
            self.github.upload({"id": 7, "tag_name": "v0.7.0"}, "x.gz", b"")

    def test_a_damaged_history_saves_nothing_and_says_so(self):
        self.shared(REAL_V1, REAL_V2)
        name = self.github.index()["versions"][1]["file"]
        whole = self.github.files[name]
        for content in (b"nonsense", gzip.compress(REAL_V1), whole[1][:-20]):
            self.github.files[name] = (whole[0], content)
            with self.assertLogs("bronze.history", "ERROR"):
                self.assertFalse(history.start("lgbf"))
            self.assertFalse(Snapshot.objects.exists())
            self.assertEqual(Outbox.objects.filter(subject="No shared history").count(), 1)
            Outbox.objects.all().delete()  # sent

    def test_the_index_may_only_say_what_is_allowed(self):
        self.shared(REAL_V1)
        for key, value in (
            ("source", "lfr_2024-25_00"),
            ("url", "https://evil.example/f.csv"),
            ("url", "javascript:alert(1)"),
            ("url", "https://" + history.HOST + "/" + "x" * 2000),
            ("file", "../../app.sqlite3"),
            ("sha256", "x"),
            ("size", 10**12),
            ("ingested_at", "2999-01-01T00:00:00+00:00"),
            ("ingested_at", "2020-01-01T00:00:00"),
        ):
            index = self.github.index()
            index["versions"][0][key] = value
            with self.subTest(key), self.assertRaises(history.HistoryError):
                history.read_index(json.dumps(index).encode(), "lgbf")
        index = self.github.index()  # gov.scot's addresses can be long (561 characters)
        index["versions"][0]["url"] = "https://" + history.HOST + "/" + "x" * 600
        self.assertTrue(history.read_index(json.dumps(index).encode(), "lgbf"))

    def test_without_a_release_or_an_address_it_starts_with_todays_files(self):
        self.assertFalse(history.start("lgbf"))
        self.assertEqual(history.fetch(), (True, "No historic files are shared yet."))
        self.shared(REAL_V1)
        with override_settings(HISTORY_REPO=""):
            self.assertFalse(history.start("lgbf"))
        self.save(REAL_V2, 0)  # an install that already has data only gets it if asked
        self.assertFalse(history.start("lgbf"))
        self.assertEqual(Snapshot.objects.count(), 1)

    def test_an_install_with_data_can_fetch_it_later(self):
        self.shared(REAL_V1, REAL_V3, REAL_V2)
        self.save(REAL_V2, 0.5)
        build_stale()
        self.assertIsNone(IndicatorValue.objects.get().amendments)
        # The shared copy of V2 is what's saved here already, half a day later.
        self.assertEqual(history.fetch(), (True, "Historic files added: 2 LGBF."))
        newest, *older = Snapshot.objects.all()
        self.assertEqual(gzip.decompress(newest.original.content), REAL_V2)
        self.assertEqual([item.rows.count() for item in older], [0, 0])
        self.assertEqual(newest.rows.count(), 1)
        (build,) = build_stale()
        self.assertTrue(build.ok, build.problems)
        changes = [a["changes"]["value"] for a in IndicatorValue.objects.get().amendments]
        self.assertEqual(changes, [{"from": 1.0, "to": 9.0}, {"from": 9.0, "to": 1.5}])
        self.assertEqual(build_stale(), [])  # worked out once
        self.assertEqual(history.fetch(), (True, "You already have every shared file."))
        # The next version carries on from there.
        self.save(REAL_V1, 0)
        build_stale()
        self.assertEqual(len(IndicatorValue.objects.get().amendments), 3)

    def test_shared_files_can_fill_gaps_or_be_newer(self):
        self.shared(REAL_V1, REAL_V3, REAL_V2)  # 3, 2 and 1 days ago
        self.save(REAL_V1, 2.5)
        build_stale()
        self.assertEqual(history.fetch(), (True, "Historic files added: 2 LGBF."))
        build_stale()
        row = IndicatorValue.objects.get()
        self.assertEqual((row.value, len(row.amendments)), (1.5, 2))
        self.assertEqual(Snapshot.objects.first().rows.count(), 1)

    def test_a_failure_when_asked_changes_nothing_and_says_so(self):
        self.shared(REAL_V1)
        self.save(REAL_V2, 0)
        name = self.github.index()["versions"][0]["file"]
        self.github.files[name] = (1, b"nonsense")
        with self.assertLogs("bronze.history", "ERROR"):
            worked, said = history.fetch()
        self.assertFalse(worked)
        self.assertIn("Nothing was changed", said)
        self.assertEqual(Snapshot.objects.count(), 1)

    def workbook(self, content, days, name="book.xlsx", key="lfr_2024-25_05"):
        return lfr.save_version(
            key, content, name, url=f"https://{lfr.HOST}/{name}", modified="then",
            now=timezone.now() - timedelta(days=days),
        )  # fmt: skip

    def test_council_spending_is_shared_and_its_amendments_worked_out(self):
        use_small_pack()
        before = transaction.savepoint()
        # Made once: a workbook holds the second it was made, so a second copy may differ.
        changed = both(fife=more_support())
        self.workbook(both(), 5)
        self.workbook(b"%PDF-1.7 %%EOF", 5, "guide.pdf", "lfr_2024-25_guidance")
        self.workbook(changed, 3)
        self.assertEqual(share.publish(self.github, "lfr"), 2)  # no documents
        self.assertIn("Crown copyright", self.github.index()["credit"])
        transaction.savepoint_rollback(before)

        self.workbook(changed, 1)
        spending.build_spending()
        rows = CouncilSpending.objects.filter(service_code="roads.construction")
        self.assertIsNone(rows.get(local_authority="Fife", measure_code="support").amendments)
        self.assertEqual(history.fetch(), (True, "Historic files added: 1 council spending."))
        self.assertEqual(len(spending.build_spending()), 1)
        (change,) = rows.get(local_authority="Fife", measure_code="support").amendments
        self.assertEqual(change["changes"]["amount"]["to"], 10)
        self.assertEqual(spending.build_spending(), [])
        self.assertFalse(history.start("lfr"))

    def test_any_source_is_shared_and_a_new_install_starts_with_it(self):
        def saved(key, content, days, host=public.SSN, name="report.xlsx"):
            return lfr.save_version(
                key, content, name, url=f"https://{host}/{name}", modified="then",
                now=timezone.now() - timedelta(days=days),
            )  # fmt: skip

        book = both()  # any whole workbook
        before = transaction.savepoint()
        saved("ccr_fife_2024", book, 3)
        saved("ccr_fife_2023", book, 2)
        saved("phs_other", book, 2)  # another source's: not this family's
        self.assertEqual(share.publish(self.github, "ccr"), 2)
        self.assertIn("publisher's terms", self.github.index()["licence"])
        transaction.savepoint_rollback(before)

        self.assertTrue(history.start("ccr"))
        self.assertEqual(sorted(Snapshot.objects.values_list("source", flat=True)),
                         ["ccr_fife_2023", "ccr_fife_2024"])  # fmt: skip
        self.assertFalse(history.start("ccr"))  # once, on a new install
        index = self.github.index()
        for key, value in (("source", "ccr_fife_2024_x"), ("source", "phs_other"),
                           ("url", "https://www.gov.scot/report.xlsx")):  # fmt: skip
            changed = json.loads(json.dumps(index))
            changed["versions"][0][key] = value
            with self.subTest(value), self.assertRaises(history.HistoryError):
                history.read_index(json.dumps(changed).encode(), "ccr")

    def test_the_scheduler_loads_a_sources_history_before_its_files(self):
        before = transaction.savepoint()
        lfr.save_version("ccr_fife_2024", both(), "report.xlsx",
                         url=f"https://{public.SSN}/report.xlsx", modified="then",
                         now=timezone.now() - timedelta(days=2))  # fmt: skip
        share.publish(self.github, "ccr")
        transaction.savepoint_rollback(before)
        order = []
        with (
            patch.object(run_scheduler, "ingest"),
            patch.object(run_scheduler.upkeep, "look_after"),
            patch.object(run_scheduler.packs, "update_all"),
            patch.object(run_scheduler.history, "start", wraps=history.start),
            patch.object(run_scheduler.lfr, "due", return_value=False),
            patch.object(run_scheduler.public, "due", return_value=["ccr"]),
            patch.object(run_scheduler.public, "ingest",
                         lambda source: order.append(Snapshot.objects.count())),
            patch.object(run_scheduler.datasets, "build_all"),
            patch.object(run_scheduler.time, "sleep", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):  # fmt: skip
            call_command("run_scheduler")
        self.assertEqual(order, [1])

    def test_every_source_is_a_family_of_its_own_files(self):
        self.assertEqual(set(history.FAMILIES), {"lgbf", "lfr", *public.SOURCES})
        swf = history.FAMILIES["swf"]
        self.assertTrue(swf.allows("dhp_202503", "xlsx"))  # the housing payments' files too
        self.assertFalse(swf.allows("swf_202503", "pdf"))
        self.assertTrue(history.FAMILIES["ofcom"].allows("ofcom_coverage_202407", "zip"))
        with override_settings(SHARE_HISTORY=["nosuch"]), self.assertRaises(CommandError):
            call_command("watch_sources")

    def test_one_family_failing_does_not_stop_the_other(self):
        self.shared(REAL_V1)

        def load(family):
            if family == "lfr":
                raise history.HistoryError("It's damaged")
            return 3

        with patch.object(history, "load", load), self.assertLogs("bronze.history", "ERROR"):
            worked, said = history.fetch()
        self.assertFalse(worked)
        self.assertIn("council spending files couldn't be fetched: It's damaged.", said)
        self.assertIn("added: 3 LGBF", said)
