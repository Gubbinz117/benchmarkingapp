"""Removing a care service's personal details (removal.py), and the Datastore's monthly files."""

import gzip
import hashlib
from datetime import timedelta
from unittest.mock import patch

from django.db import DatabaseError, transaction
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from accounts.testing import SignedIn
from silver import drafts

from . import public, removal
from .lfr import save_version
from .models import Blanking, OriginalFile, RemovedService, Snapshot

HEADER = (
    "CSNumber,CareService,ServiceName,Address_line_1,Manager_Name,Eforms_email_address,"
    "ServiceProvider,Council_Area_Name,MinGrade"
)
MINDER = (
    'CS2010000001,Child Minding,Jo Bloggs,"1 Main St, Town",Jo Bloggs,jo@example.org,'
    "Jo Bloggs,Fife,5"
)
HOME = (
    "CS2003000002,Care Home Service,Hill House,2 Hill Rd,A Manager,home@example.org,Care Ltd,Fife,4"
)


def datastore(*lines: str, header: str = HEADER) -> bytes:
    return ("\r\n".join([header, *lines]) + "\r\n").encode("cp1252")


def save(key: str, content: bytes, days_ago: int = 0) -> Snapshot:
    now = timezone.now() - timedelta(days=days_ago)
    return save_version(key, content, f"{key}.csv", url=f"https://example.org/{key}.csv",
                        modified="", now=now)  # fmt: skip


def kept(snapshot: Snapshot) -> str:
    return gzip.decompress(OriginalFile.objects.get(snapshot=snapshot).content).decode("cp1252")


class BlankTests(TestCase):
    def test_only_the_listed_services_details_go(self):
        content = datastore(MINDER, HOME)
        new, changed = removal.blank(content, {"CS2010000001": False})
        self.assertEqual(changed, 1)
        text = new.decode("cp1252")
        self.assertNotIn("Main St", text)
        self.assertNotIn("jo@example.org", text)
        self.assertIn("CS2010000001,Child Minding,Jo Bloggs,,,,Jo Bloggs,Fife,5", text)  # name kept
        self.assertIn(HOME, text)  # everyone else's line as it was
        new, _ = removal.blank(content, {"CS2010000001": True})
        self.assertNotIn("Jo Bloggs", new.decode("cp1252"))
        self.assertEqual(removal.blank(new, {"CS2010000001": True}), (new, 0))  # done already
        self.assertEqual(removal.blank(content, {}), (content, 0))

    def test_an_older_spelling_of_the_number_column(self):
        content = datastore(MINDER, header=HEADER.replace("CSNumber", "CaseNumber"))
        self.assertEqual(removal.blank(content, {"CS2010000001": True})[1], 1)
        with self.assertRaises(removal.RemovalError):
            removal.blank(b"Code,Name\r\nCS2010000001,Jo\r\n", {"CS2010000001": True})

    def test_a_number_must_look_like_one(self):
        self.assertEqual(removal.clean_number(" cs2010 000001 "), "CS2010000001")
        for wrong in ("", "2010000001", "CS12", "CS2010000001; DROP"):
            with self.assertRaises(removal.RemovalError):
                removal.clean_number(wrong)


class RemoveTests(TestCase):
    def test_every_saved_version_is_blanked_and_its_checksum_kept(self):
        old = save("ci_datastore_202503", datastore(MINDER, HOME), days_ago=30)
        new = save("ci_datastore_202603", datastore(MINDER))
        sums = {s.pk: s.sha256 for s in (old, new)}
        removal.remove("CS2010000001", name_too=True)
        for snapshot in (old, new):
            self.assertNotIn("Jo Bloggs", kept(snapshot))
            self.assertEqual(Snapshot.objects.get(pk=snapshot.pk).sha256, sums[snapshot.pk])
        self.assertIn(HOME, kept(old))
        self.assertFalse(Blanking.objects.exists())
        entry = RemovedService.objects.get()
        self.assertTrue(entry.name_too and entry.done_at)
        self.assertEqual(set(vars(entry)) & {"name", "manager", "email"}, set())  # no details

    def test_the_database_allows_only_this_and_only_for_these_files(self):
        other = save("sepa_materials", b"GeographyCode,Value\r\nS1,2\r\n")
        mine = save("ci_datastore_202603", datastore(MINDER))
        for snapshot in (other, mine):  # no permit
            with self.assertRaises(DatabaseError), transaction.atomic():
                OriginalFile.objects.filter(snapshot=snapshot).update(content=b"")
        with self.assertRaises(DatabaseError), transaction.atomic():
            Blanking.objects.create(snapshot=other)  # not a file with personal details
        with transaction.atomic():
            Blanking.objects.create(snapshot=mine)
            spare = save("ci_datastore_202602", datastore(HOME), days_ago=30)
            with self.assertRaises(DatabaseError), transaction.atomic():
                OriginalFile.objects.filter(snapshot=mine).update(snapshot=spare)  # only content
            with self.assertRaises(DatabaseError), transaction.atomic():
                OriginalFile.objects.filter(snapshot=mine).delete()  # never deleted
            with self.assertRaises(DatabaseError), transaction.atomic():
                Snapshot.objects.filter(pk=mine.pk).update(sha256="x")
            Blanking.objects.filter(snapshot=mine).delete()

    def test_a_new_file_leaves_removed_details_out_before_its_saved(self):
        removal.remove("CS2010000001", name_too=False)
        content = datastore(MINDER, HOME)
        found = public.Found(public.CI_FILES, "https://x/260430datastoreexternal.csv")
        item = public.PublicFile("ci_datastore_202604", "ci", "Datastore", found)
        with patch.object(public, "download", return_value=(content, "")):
            self.assertTrue(public.save(item, timezone.now()))
            self.assertFalse(public.save(item, timezone.now()))  # the same download: not new
        snapshot = Snapshot.objects.get(source="ci_datastore_202604")
        self.assertNotIn("jo@example.org", kept(snapshot))
        self.assertEqual(snapshot.sha256, hashlib.sha256(content).hexdigest())

    def test_the_collector_takes_the_apps_list(self):
        snapshot = save("ci_datastore_202603", datastore(MINDER))
        drafts.answer({"remove": [{"number": "CS2010000001", "name_too": True}]})
        self.assertNotIn("Jo Bloggs", kept(snapshot))
        for wrong in ({"remove": "CS1"}, {"remove": [{"number": "nope"}]}):
            with self.assertRaises(drafts.review.ChoiceError):
                drafts.answer(wrong)

    @override_settings(COLLECTOR_URL="http://collector.test", COLLECTOR_KEY="k" * 40)
    def test_the_app_tells_its_collector_once(self):
        removal.remove("CS2010000001", name_too=False)
        with patch("silver.collector_api.call", return_value={}) as call:
            self.assertEqual(removal.tell_collector(), 1)
            self.assertEqual(removal.tell_collector(), 0)
        call.assert_called_once_with({"remove": [{"number": "CS2010000001", "name_too": False}]})
        self.assertTrue(RemovedService.objects.get().sent)


class PageTests(SignedIn, TestCase):
    def test_an_administrator_sees_whats_held_then_removes_it(self):
        snapshot = save("ci_datastore_202603", datastore(MINDER, HOME))
        page = self.client.get("/data/removals/?q=bloggs")
        self.assertContains(page, "jo@example.org")
        self.assertContains(page, "CS2010000001")
        self.assertNotContains(page, "home@example.org")
        self.client.post("/data/removals/", {"number": "CS2010000001", "name_too": "on"})
        self.assertContains(self.client.get("/data/removals/"), "Waiting")
        self.assertIn("Jo Bloggs", kept(snapshot))  # the scheduler does it
        removal.run_waiting()
        self.assertNotIn("Jo Bloggs", kept(snapshot))
        self.assertNotContains(self.client.get("/data/removals/?q=CS2010000001"), "jo@example.org")
        self.assertContains(
            self.client.post("/data/removals/", {"number": "x"}), "registration number"
        )

    def test_only_administrators(self):
        self.client.force_login(User.objects.create(username="someone"))
        self.assertEqual(self.client.get("/data/removals/").status_code, 403)


class MonthlyTests(TestCase):
    def test_each_release_by_the_day_its_as_at(self):
        listing = "".join(
            f'<a href="/resources-data/publications-and-statistics/library/{slug}">{title}</a>'
            for slug, title in (("datastore-30-nov-2026", "Datastore as at 30 November 2026"),
                                ("datastore-31-03-2018", "As at March 2018"),
                                ("other", "Annual report 2026"))
        ).encode()  # fmt: skip
        file = f'<a href="https://{public.CI_FILES}/assets/resources/datastore/x.csv">CSV</a>'
        find = next(f for f in public.files_of("ci")).find

        def download(url, host, since=""):
            return (listing if url.endswith("/datastore") else file.encode()), ""

        with patch.object(public, "download", side_effect=download):
            found = find.addresses()
            self.assertEqual(sorted(found), ["201803", "202611"])
            self.assertEqual(
                sorted(find.addresses(frozenset({"201803", "202611"}))), ["201803", "202611"]
            )
        elsewhere = file.replace(public.CI_FILES, "elsewhere.example").encode()
        with patch.object(public, "download", side_effect=lambda u, h, s="": (
                listing if u.endswith("/datastore") else elsewhere, "")):  # fmt: skip
            with self.assertRaises(ValueError):
                find.addresses()
