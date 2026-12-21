"""New names: what they might be, choosing, and the link between the app and the collector."""

import io
import json
import subprocess
import sys
import tempfile
import time
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, SimpleTestCase, TestCase, override_settings

from accounts.models import Outbox
from accounts.testing import SignedIn
from bronze.models import Check

from . import collector_api, lfr, lfr_names, name_views, packs, review, spending
from .collector_api import CollectorError
from .management.commands import run_collector, watch_sources
from .models import CouncilSpending, NameChoice, NameReview, RuleDraft
from .test_lfr import roads
from .test_spending import SMALL, both, save, use_small_pack
from .test_watch import FakeGitHub

KEY = "a-long-enough-secret-for-the-tests-1234"
LINKED = {"COLLECTOR_URL": "http://192.0.2.1:8889", "COLLECTOR_KEY": KEY}
ONE = {"family": "lfr", "code": "05", "kind": "lines"}


def renamed():
    rows = roads(support="Back office")
    return both(rows, rows)


def choice(name, action, target="", **more):
    return {"code": "05", "kind": "lines", "name": name, "action": action, "target": target} | more


class MatchingTests(SimpleTestCase):
    def test_wording_and_figures_both_count(self):
        self.assertEqual(lfr_names.alike("income > school meals", "income > school meal"), 1)
        self.assertLess(lfr_names.alike("fees", "grants"), 0.1)
        now = {("a", str(n)): n for n in range(1, 10)}
        self.assertEqual(lfr_names.close(now, now), 1)
        self.assertIsNone(lfr_names.close({("a", "1"): 5}, now))

    def test_choices_make_rules_and_never_touch_the_old_ones(self):
        before = json.dumps(SMALL)
        made = lfr_names.apply(
            SMALL,
            [
                choice("expenditure > back office", "same", "support"),
                choice("expenditure > drones", "new", "drones", title="Drones", totals=["gross"]),
                choice("expenditure > nonsense", "ignore"),
            ],
        )
        rules = lfr.Rules(made, "05")
        self.assertEqual(rules.find("lines", ["Expenditure", "Back Office"]), "support")
        self.assertEqual(rules.find("lines", ["Expenditure", "Drones"]), "drones")
        self.assertEqual(rules.find("lines", ["Expenditure", "Nonsense"]), "")
        self.assertIn("drones", rules.lines["gross"]["total_of"])
        # A total the returns share is copied, so the others don't gain a part they lack.
        self.assertNotIn("drones", made["lines"]["gross"]["total_of"])
        self.assertEqual(json.dumps(SMALL), before)
        with self.assertRaises(lfr.PackShapeError):
            lfr_names.apply(SMALL, [choice("expenditure > x", "same", "nothing")])

    def test_something_new_is_counted_in_the_total_that_lacks_it(self):
        rows = roads()
        rows.insert(11, [None, "Drones", 1, 2, 3, 5, 4, 7, 99])
        for column in range(2, 8):
            rows[12][column] += rows[11][column]  # gross
            rows[17][column] += rows[11][column]  # net

        def read(pack, code):
            reading = lfr.Reading()
            lfr.read_sheet(rows, "Fife", lfr.Rules(pack, code), "2024-25", reading)
            return [reading]

        (unknown,) = read(SMALL, "05")[0].unknown
        (done,) = lfr_names.settle(
            SMALL, [choice(unknown[1], "new", title="Drones and robots")], read
        )
        self.assertEqual((done["target"], done["totals"]), ("drones_and_robots", ["gross"]))
        made = lfr_names.apply(SMALL, [done])
        self.assertEqual(lfr.check(read(made, "05")[0], made, "05"), [])


class SuggestionTests(SimpleTestCase):
    def test_the_surest_pairs_come_first_and_no_answer_twice(self):
        def ask(name, **scores):
            options = [{"id": found, "score": score} for found, score in scores.items()]
            return {**ONE, "name": name, "options": options}

        found = name_views.pair_up(
            [ask("a", x=0.8, y=0.7), ask("b", x=0.9), ask("c", z=0.2), ask("d")]
        )
        self.assertEqual({k[3]: v for k, v in found.items()}, {"a": "same:y", "b": "same:x"})


class PageTests(SignedIn, TestCase):
    """The page on an install without a collector."""

    def setUp(self):
        super().setUp()
        self.user.is_staff = True
        self.user.save()
        use_small_pack()
        save(both(), "lfr_2023-24_05")
        save(renamed())
        with self.assertLogs("silver", "ERROR"):
            spending.build_spending()

    def form(self, **more):
        (question,) = review.spending_questions(spending.current_pack())
        return {
            "family": "lfr", "asked": "1", "action": "save", "code:1": "05", "kind:1": "lines",
            "name:1": question["name"], "answer:1": "same:support",
        } | more  # fmt: skip

    def test_the_best_match_is_suggested_but_never_used_unasked(self):
        page = self.client.get("/data/names/")
        self.assertContains(page, "Back office")
        self.assertContains(page, 'data-suggested="same:support"')
        self.assertContains(page, "figures 100% like the year before")
        self.assertNotContains(page, "selected")
        self.assertContains(self.client.get("/data/"), "New names")
        self.assertFalse(CouncilSpending.objects.filter(year="2024-25").exists())

    def test_a_name_in_several_years_is_asked_once_with_the_first_years_evidence(self):
        for years_on, source in enumerate(("lfr_2025-26_05", "lfr_2026-27_05"), 1):
            save(renamed(), source, days=years_on)
        with self.assertLogs("silver", "ERROR"):
            spending.build_spending()
        NameReview.objects.filter(source="lfr_2026-27_05").update(
            questions=[
                item | {"options": []}
                for item in NameReview.objects.get(source="lfr_2026-27_05").questions
            ]
        )
        (question,) = review.spending_questions(spending.current_pack())
        self.assertEqual(question["years"], ["2026-27", "2025-26", "2024-25"])
        self.assertEqual(question["options"][0]["id"], "support")

    def test_a_choice_loads_the_workbook_and_can_be_undone(self):
        self.assertRedirects(
            self.client.post("/data/names/", self.form()), "/data/names/?done=loading"
        )
        (build,) = [b for b in spending.build_spending() if b.source == "lfr_2024-25_05"]
        self.assertTrue(build.ok, build.problems)
        row = CouncilSpending.objects.filter(year="2024-25", measure_code="support")
        self.assertEqual(row.get(local_authority="Fife", service_code="roads.lighting").amount, 4)
        self.assertFalse(NameReview.objects.exists())
        self.assertEqual(NameChoice.objects.get().decided_by, self.user.username)
        page = self.client.get("/data/names/")
        self.assertContains(page, "Nothing to settle")
        gone = {"action": "undo", **ONE, "name": NameChoice.objects.get().name}
        self.client.post("/data/names/", gone)
        self.assertFalse(NameChoice.objects.exists())

    def test_published_rules_replace_a_choice(self):
        self.client.post("/data/names/", self.form())
        made = lfr_names.apply(SMALL, [choice("expenditure > back office", "same", "support")])
        review.settle_waiting(made)
        self.assertFalse(NameChoice.objects.exists())

    def test_answers_nobody_asked_for_are_refused(self):
        for wrong in (
            {"answer:1": "same:nothing"},
            {"answer:1": "delete"},
            {"name:1": "something else"},
            {"answer:1": ""},
        ):
            answer = self.client.post("/data/names/", self.form(**wrong))
            self.assertEqual(answer.status_code, 400)
        self.assertFalse(NameChoice.objects.exists())

    def test_only_administrators(self):
        self.user.is_staff = False
        self.user.save()
        self.assertEqual(self.client.get("/data/names/").status_code, 403)

    @override_settings(**LINKED)
    def test_a_silent_collector_leaves_the_page_working(self):
        with patch.object(collector_api, "call", side_effect=CollectorError("No answer.")):
            self.assertContains(self.client.get("/data/names/"), "No answer.")
            answer = self.client.post("/data/names/", self.form())
        self.assertEqual(answer.status_code, 302)
        self.assertEqual(NameChoice.objects.count(), 1)

    @override_settings(**LINKED)
    def test_a_choice_goes_to_the_collector_too(self):
        sent = []
        question = review.spending_questions(spending.current_pack())
        draft = {"family": "lfr", "number": 3, "state": "waiting", "questions": question,
                 "url": "javascript:alert(1)", "findings": [], "problems": []}  # fmt: skip

        def call(data=None):
            sent.append(data)
            return {"drafts": [draft], "choices": []}

        with patch.object(collector_api, "call", call):
            page = self.client.get("/data/names/")
            self.assertContains(page, "Save and make the rules")
            self.assertNotContains(page, "javascript:")
            self.client.post("/data/names/", self.form(action="make", collector="yes"))
        (posted,) = filter(None, sent)
        self.assertEqual((posted["action"], posted["answers"][0]["target"]), ("make", "support"))
        self.assertNotIn(self.user.username, json.dumps(posted))
        self.assertEqual(NameChoice.objects.count(), 1)


@override_settings(ROOT_URLCONF="config.collector_urls", COLLECTOR_KEY=KEY)
class ApiTests(TestCase):
    def setUp(self):
        cache.clear()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        changed = override_settings(DATA_DIR=self.folder)
        changed.enable()
        self.addCleanup(changed.disable)

    def send(self, data=None, key=KEY, when=None, sign=None, path=collector_api.PATH):
        body = b"" if data is None else json.dumps(data).encode()
        method, when = "GET" if data is None else "POST", when or str(time.time())
        with override_settings(COLLECTOR_KEY=key):
            made = sign or collector_api.signature(method, path, when, body)
        return Client().generic(
            method, collector_api.PATH, body, "application/json",
            headers={"X-Time": when, "X-Signature": made},
        )  # fmt: skip

    def test_only_signed_fresh_and_unused_requests(self):
        self.assertEqual(self.send().status_code, 200)
        for wrong in (
            {"key": "another-secret-that-is-long-enough-12345"},
            {"when": str(time.time() - 1000)},
            {"when": "nan"},
            {"when": "soon"},
            {"sign": "0" * 64},
            {"sign": "é"},
            {"path": "/other"},
        ):
            self.assertEqual(self.send(**wrong).status_code, 403, wrong)
        now = str(time.time())
        self.assertEqual([self.send(when=now).status_code for _ in range(2)], [200, 403])
        self.assertEqual(Client().get(collector_api.PATH).status_code, 403)
        with override_settings(COLLECTOR_KEY=""):
            self.assertEqual(self.send(key="").status_code, 403)

    def test_only_a_signed_request_links_them(self):
        self.send(sign="0" * 64)
        self.assertFalse(collector_api.is_linked())
        self.send()
        self.assertTrue(collector_api.is_linked())

    def test_the_collector_keeps_its_key_and_hides_it_once_linked(self):
        def start(**more):
            made = subprocess.run(
                [sys.executable, "deploy/collector-key.py"], cwd=settings.BASE_DIR, check=True,
                capture_output=True, text=True, env={"DATA_DIR": str(self.folder), **more},
            )  # fmt: skip
            return made.stdout.strip(), made.stderr

        key, log = start()
        self.assertGreaterEqual(len(key), 32)
        self.assertIn(key, log)
        self.assertEqual((self.folder / "app-key").stat().st_mode & 0o777, 0o600)
        self.assertEqual(start()[0], key)
        self.send(key=KEY)  # linked
        again, log = start()
        self.assertEqual(again, key)
        self.assertNotIn(key, log)
        new, log = start(NEW_KEY="again")
        self.assertNotEqual(new, key)
        self.assertIn(new, log)
        self.assertEqual(start(NEW_KEY="again")[0], new)
        self.assertEqual(start()[0], new)

    def test_it_serves_nothing_else(self):
        for path in ("/", "/login/", "/setup/", "/data/", "/data/names/"):
            self.assertEqual(Client().get(path).status_code, 404)

    def test_what_it_refuses(self):
        for wrong in (
            [],
            {},
            {"action": "make", "family": "lfr"},
            {"action": "x", "family": "lfr"},
        ):
            self.assertEqual(self.send(wrong).status_code, 409, wrong)

    def test_the_app_reaches_it(self):
        """The real call, with the network swapped for this test's collector."""

        class Opener:
            def open(self, request, timeout):
                headers = {k.title(): v for k, v in request.header_items()}
                answer = Client().generic(
                    request.get_method(), request.selector, request.data or b"",
                    "application/json", headers=headers,
                )  # fmt: skip
                if answer.status_code != 200:
                    raise collector_api.urllib.error.HTTPError(
                        request.full_url, answer.status_code, "", {}, io.BytesIO(answer.content)
                    )
                return nullcontext(io.BytesIO(answer.content))

        with (
            override_settings(COLLECTOR_URL="http://192.0.2.1:8889"),
            patch.object(collector_api.urllib.request, "build_opener", lambda *_: Opener()),
        ):
            self.assertEqual(collector_api.call(), {"drafts": [], "choices": []})
            with self.assertRaisesMessage(CollectorError, "no draft rules"):
                collector_api.call({"action": "make", "family": "lfr"})


@override_settings(NTFY_URL="https://ntfy.example/topic", GH_TOKEN="t")
class CollectorSpendingTests(TestCase):
    """From a renamed line to a pull request, with a stand-in for GitHub."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.github = Path(folder.name), FakeGitHub()
        (self.folder / "app-linked").touch()
        content = json.dumps(SMALL | {"number": 1}).encode()
        for target, name, value in (
            (watch_sources, "GitHub", lambda repo, token: self.github),
            (watch_sources, "send_waiting", lambda: 0),
            (watch_sources.lfr, "ingest", lambda: Check(outcome="unchanged")),
            (packs, "built_in", lambda source: [(1, content)]),
            (self.github, "newest_pack", lambda source: 1),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        save(both(), "lfr_2023-24_05")
        save(renamed())

    def look(self):
        with override_settings(DATA_DIR=self.folder):
            call_command("watch_sources", propose=True, only="lfr", stdout=io.StringIO())
        return RuleDraft.objects.first()

    def answer(self, action="make", target="support"):
        from . import drafts

        (question,) = drafts.questions("lfr")
        name = {**ONE, "name": question["name"], "action": "same", "target": target}
        drafts.answer({"family": "lfr", "action": action, "answers": [name]})

    def test_nothing_is_offered_until_a_person_answers(self):
        draft = self.look()
        self.assertEqual((draft.state, draft.number), ("waiting", 2))
        self.assertEqual(self.github.pulls, [])
        self.look()
        self.assertEqual(Outbox.objects.count(), 1)  # told once
        self.answer()
        draft = self.look()
        self.assertEqual((draft.state, draft.problems), ("offered", []))
        (pull,) = self.github.pulls
        self.assertFalse(pull["draft"])
        self.assertIn("Chosen by a person", pull["body"])
        self.assertEqual(self.look().state, "offered")
        self.assertEqual(len(self.github.pulls), 1)

    def test_an_answer_that_fails_the_tests_isnt_offered(self):
        self.look()
        self.answer(target="other_income")
        draft = self.look()
        self.assertEqual(draft.state, "failed")
        self.assertTrue(draft.problems)
        self.assertEqual(self.github.pulls, [])

    def test_the_loop_does_what_was_asked_and_says_if_it_couldnt(self):
        self.look()
        self.answer("hand over")
        with patch.object(run_collector, "call_command", side_effect=OSError):
            with self.assertLogs("silver", "ERROR"):
                run_collector.Command().do_what_was_asked()
        draft = RuleDraft.objects.get()
        self.assertEqual(draft.state, "failed")
        self.assertIn("couldn't finish", draft.problems[0])

    def test_without_a_link_it_only_says_so(self):
        (self.folder / "app-linked").unlink()
        self.look()
        self.look()
        self.assertFalse(RuleDraft.objects.exists())
        self.assertEqual(Outbox.objects.get().subject, "Council spending has new names")
