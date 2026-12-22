"""The watcher, tried on altered copies of a file: settled by proof, or left for a person."""

import base64
import csv
import io
import json
import tempfile
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from accounts.models import Outbox
from bronze import ingest as ingest_module
from bronze.models import Check
from bronze.sources import SOURCES
from bronze.tests import run

from . import drafts, packs, propose, watch
from .github import GitHub, GitHubError
from .management.commands import run_collector, watch_sources
from .models import RuleDraft
from .test_checks import COLUMNS, rows
from .test_packs import only_the_first_lgbf_pack

BASE = json.loads((packs.BUILT_IN / "lgbf" / "1.json").read_bytes())
REAL = "lgbf_real"


def table(made=None):
    """The file as a header and lines, with a different figure in every column."""
    made = made or rows(years=["2021-22", "2022-23", "2023-24"])
    made += [row | {"code": "ENV01"} for row in made if row["code"] == "CHN10"]
    lines = [COLUMNS]
    for n, row in enumerate(made):
        figures = [row["value"], row["numerator"], row["denominator"]]
        others = [1000 + n * 1.5, 2000 + n * 2.5, 3000 + n, 4000 + n * 3, 5000 + n * 7, 6000 + n]
        lines.append([row["code"], row["council"], row["year"], row["group"], *figures, *others])
    return lines


def as_csv(lines) -> bytes:
    out = io.StringIO()
    csv.writer(out).writerows(lines)
    return out.getvalue().encode()


def renamed(lines, **names):
    return [[names.get(c, c) for c in lines[0]], *lines[1:]]


def draft_after(*versions):
    for version in versions:
        run(as_csv(version))
    draft = watch.draft_for("lgbf", BASE)
    watch.compare_saved(draft, REAL)
    if draft.findings:
        watch.finish(draft, BASE, "2026-12-21")
    return draft


class CompareTests(TestCase):
    def columns(self, draft, target):
        return draft.content["files"][REAL]["columns"][target]

    def test_the_same_layout_needs_nothing(self):
        moved = [[*line[5:], *line[:5]] for line in table()]  # order doesn't matter
        more = table(rows(years=["2021-22", "2022-23", "2023-24", "2024-25"]))
        self.assertEqual(draft_after(table(), moved, more).findings, [])

    def test_moved_headers_and_empty_columns_need_nothing(self):
        lower = [["Published in March"], [], *[[*line, "", ""] for line in table()]]
        draft = draft_after(table(), lower)
        self.assertEqual((draft.findings, draft.problems), ([], []))

    def test_a_renamed_column_is_proved_by_its_figures(self):
        new = renamed(table(), LA_IndicatorReal="Real terms £", Year="Period", Code="Ref")
        draft = draft_after(table(), new)
        self.assertTrue(draft.ready, (draft.findings, draft.problems))
        self.assertEqual(self.columns(draft, "value")[-1], "Real terms")
        self.assertEqual(self.columns(draft, "year")[-1], "Period")
        self.assertEqual(self.columns(draft, "code")[-1], "Ref")
        self.assertEqual(draft.content["number"], 2)
        # The install reads the new version with it, and the old one still.
        self.assertEqual(packs.try_pack(draft.content), ("", []))

    def test_renamed_twice_keeps_both_names(self):
        first = renamed(table(), LA_IndicatorReal="Alpha")
        second = renamed(table(), LA_IndicatorReal="Beta")
        draft = draft_after(table(), first, second)
        self.assertTrue(draft.ready, draft.problems)
        self.assertEqual(self.columns(draft, "value")[-2:], ["Alpha", "Beta"])

    def left_for_a_person(self, version):
        draft = draft_after(table(), version)
        self.assertFalse(draft.ready)
        self.assertEqual(self.columns(draft, "value"), BASE_COLUMNS["value"])
        self.assertIn("No column found for value", draft.findings[0].what)

    def test_different_figures_prove_nothing(self):
        changed = renamed(table(), LA_IndicatorReal="Score")
        for n, line in enumerate(changed[1:]):
            line[4] = 7 + n * n
        self.left_for_a_person(changed)

    def test_two_columns_with_the_same_figures_prove_nothing(self):
        twice = [[*line, line[4]] for line in renamed(table(), LA_IndicatorReal="A")]
        twice[0][-1] = "B"
        self.left_for_a_person(twice)

    def test_a_removed_column_is_left_for_a_person(self):
        self.left_for_a_person([[*line[:4], *line[5:]] for line in table()])

    def test_swapped_names_are_caught_by_the_checks(self):
        """Both names are known, so only the figures can show it."""
        swap = {"LA_Numerator_real": "LA_Den_Real", "LA_Den_Real": "LA_Numerator_real"}
        draft = draft_after(table(), renamed(table(), Year="Period", **swap))
        self.assertIn("swapped", " ".join(draft.problems))
        self.assertFalse(draft.ready)

    def test_a_new_column_is_left_out(self):
        new = [[*line, n] for n, line in enumerate(table())]
        new[0][-1] = "Confidence <b>`@someone`"
        draft = draft_after(table(), new)
        self.assertTrue(draft.ready, (draft.findings, draft.problems))
        self.assertEqual(draft.content["files"][REAL]["drop"], ["Confidence b someone"])
        body = propose.describe(draft)
        self.assertNotIn("@someone", body)
        self.assertNotIn("<b>", body)

    def test_a_councils_new_spelling_is_proved_by_its_figures(self):
        new = [[("Fife Kingdom" if v == "Fife" else v) for v in line] for line in table()]
        few = draft_after(table(), new)  # 9 rows are too few to be sure
        self.assertIn("nobody knows", few.findings[0].what)
        self.assertFalse(few.ready)

    def test_a_councils_new_spelling_with_enough_figures(self):
        years = [f"{y}-{(y + 1) % 100:02}" for y in range(2010, 2020)]

        def vary(row):
            row["numerator"] += years.index(row["year"]) + (row["code"] == "CHN10")
            row["value"] = row["numerator"] / row["denominator"] * 100

        old = table(rows(years=years, change=vary))
        new = [[("Fife Kingdom" if v == "Fife" else v) for v in line] for line in old]
        draft = draft_after(old, new)
        self.assertTrue(draft.ready, (draft.findings, draft.problems))
        self.assertEqual(draft.content["councils"]["Fife"], ["Fife Kingdom"])

    def test_years_written_differently_are_left_for_a_person(self):
        new = [[str(v).replace("2023-24", "2023/24") for v in line] for line in table()]
        self.assertFalse(draft_after(table(), new).ready)


BASE_COLUMNS = BASE["files"][REAL]["columns"]


def listing(**changes):
    """Spatial Hub's list of files, with one source's details changed."""
    found = {}
    for source in SOURCES:
        spec = BASE["files"][source.key]
        found[source.key] = {
            "id": spec["resource_id"],
            "name": spec["titles"][0],
            "url": f"https://{ingest_module.HOST}/{spec['file_names'][0]}",
        }
    found[REAL] |= changes
    return {resource["id"]: resource for resource in found.values()}


NEW_ID = "00000000-0000-4000-8000-000000000000"


class LocateTests(TestCase):
    def locate(self, **changes):
        draft = watch.draft_for("lgbf", BASE)
        return watch.locate(SOURCES[0], listing(**changes), draft), draft

    def test_new_ids_and_names_are_added(self):
        resource, draft = self.locate()
        self.assertEqual((resource["id"], draft.findings), (SOURCES[0].resource_id, []))
        resource, draft = self.locate(id=NEW_ID)
        self.assertEqual(draft.content["files"][REAL]["resource_id"], NEW_ID)
        url = f"https://{ingest_module.HOST}/real_2027.csv"
        resource, draft = self.locate(name="Real terms data", url=url)
        self.assertEqual(draft.content["files"][REAL]["titles"][-1], "Real terms data")
        self.assertEqual(draft.content["files"][REAL]["file_names"][-1], "real_2027.csv")
        self.assertTrue(draft.ready)

    def test_a_replaced_file_is_found_by_its_figures(self):
        run(as_csv(table()))
        changes = {
            "id": NEW_ID, "name": "Something else",
            "url": f"https://{ingest_module.HOST}/else.csv",
        }  # fmt: skip
        self.assertIsNone(self.locate(**changes)[0])
        other = [[*line[:4], *(n * 9 + 1 for _ in line[4:])] for n, line in enumerate(table())]
        other[0] = COLUMNS
        for content, expected in ((table(), NEW_ID), (other, None)):
            draft = watch.draft_for("lgbf", BASE)
            with patch.object(watch, "fetch", return_value=as_csv(content)):
                found = watch.find_moved(SOURCES[0], listing(**changes), draft)
            self.assertEqual(found and found["id"], expected)


class FakeGitHub(GitHub):
    """The parts of GitHub's API the collector may use. Anything else is an error."""

    def __init__(self):
        super().__init__("owner/repo", "a-token")
        first = (packs.BUILT_IN / "lgbf" / "1.json").read_text()
        self.trees = {"t0": {"packs/lgbf/1.json": first}}
        self.commits = {"c0": {"tree": "t0", "parents": [], "message": "First"}}
        self.branches, self.pulls, self.broken = {"main": "c0"}, [], False

    def files(self, branch):
        return self.trees[self.commits[self.branches[branch]]["tree"]]

    def count(self, branch):
        """Commits on a branch that main lacks."""
        sha, found = self.branches[branch], 0
        while sha != self.branches["main"]:
            sha, found = self.commits[sha]["parents"][0], found + 1
        return found

    def call(self, method, path, data=None):
        if self.broken and path.startswith("pulls"):
            raise GitHubError(502, path)
        path, _, query = path.partition("?")
        match method, path.split("/"):
            case "GET", ["contents", "packs", source]:
                names = [name.split("/") for name in self.files("main")]
                return [{"name": name[2]} for name in names if name[1] == source]
            case "GET", ["contents", *parts]:
                content = self.files("main")["/".join(parts)].encode()
                return {"content": base64.encodebytes(content).decode()}
            case "GET", ["git", "ref", "heads", *name]:
                if "/".join(name) not in self.branches:
                    raise GitHubError(404, path)
                return {"object": {"sha": self.branches["/".join(name)]}}
            case "GET", ["git", "commits", sha]:
                return {"tree": {"sha": self.commits[sha]["tree"]}}
            case "POST", ["git", "trees"]:
                sha = f"t{len(self.trees)}"
                added = {entry["path"]: entry["content"] for entry in data["tree"]}
                self.trees[sha] = self.trees[data["base_tree"]] | added
                return {"sha": sha}
            case "POST", ["git", "commits"]:
                assert "noreply" in data["author"]["email"] and data["author"] == data["committer"]
                sha = f"c{len(self.commits)}"
                self.commits[sha] = data
                return {"sha": sha}
            case "POST", ["git", "refs"]:
                name = data["ref"].removeprefix("refs/heads/")
                assert name.startswith("pack/") and name not in self.branches
                self.branches[name] = data["sha"]
                return {}
            case "PATCH", ["git", "refs", "heads", "pack", name]:
                assert data["force"] is False
                assert self.commits[data["sha"]]["parents"] == [self.branches[f"pack/{name}"]]
                self.branches[f"pack/{name}"] = data["sha"]
                return {}
            case "GET", ["pulls"]:
                assert query.startswith("state=open&head=owner:pack/")
                return self.pulls
            case "POST", ["pulls"]:
                assert data["base"] == "main"
                url = "https://github.com/owner/repo/pull/1"
                self.pulls.append(data | {"number": 1, "node_id": "n1", "html_url": url})
                return self.pulls[-1]
            case "PATCH", ["pulls", "1"]:
                self.pulls[0] |= data
                return self.pulls[0]
            case "POST", ["", "graphql"]:
                self.pulls[0]["draft"] = "convertPullRequestToDraft" in data["query"]
                return {}
        raise AssertionError(f"The collector may not do this: {method} {path}")


@override_settings(
    NTFY_URL="https://ntfy.example/topic", PACKS_REPO="owner/repo", GH_TOKEN="a-token"
)
class CommandTests(TestCase):
    """The whole command, with a stand-in for GitHub."""

    def setUp(self):
        only_the_first_lgbf_pack(self)
        self.enterContext(override_settings(SHARE_HISTORY=["none"]))  # "all" is the default
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.github = Path(folder.name), FakeGitHub()
        self.versions = {REAL: as_csv(table())}
        self.resources, self.spending = listing(), Check(outcome="unchanged")
        for target, name, value in (
            (watch_sources, "GitHub", lambda repo, token: self.github),
            (watch_sources, "fetch_resources", lambda: self.resources),
            (watch_sources, "send_waiting", lambda: 0),
            (watch_sources.lfr, "ingest", lambda: self.spending),
            (watch_sources.public, "ingest", lambda name: Check(outcome="unchanged")),
            (watch_sources, "SOURCES", SOURCES[:1]),
            (ingest_module, "fetch", lambda url: self.versions[REAL]),
            (watch_sources, "fetch", lambda url: self.versions[REAL]),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def watch(self, *flags):
        out = io.StringIO()
        with override_settings(DATA_DIR=self.folder):
            call_command("watch_sources", *flags, stdout=out)
        return out.getvalue()

    def notices(self):
        return list(Outbox.objects.order_by("pk").values_list("subject", flat=True))

    def rename(self, name):
        self.versions[REAL] = as_csv(renamed(table(), LA_IndicatorReal=name))

    def test_history_is_shared_only_when_asked_and_failing_is_told_once(self):
        with patch.object(watch_sources.share, "publish", return_value=1) as publish:
            self.watch("--propose")
            publish.assert_not_called()
            with override_settings(SHARE_HISTORY=["lgbf"]):
                self.watch()  # without --propose nothing is sent
                publish.assert_not_called()
                self.watch("--propose")
                publish.assert_called_once_with(self.github, "lgbf")
        with (
            override_settings(SHARE_HISTORY=["lgbf"]),
            patch.object(watch_sources.share, "publish", side_effect=GitHubError(403, "x")),
            patch.object(watch_sources, "logger"),
        ):
            for _ in range(2):
                with self.assertRaises(CommandError):
                    self.watch("--propose")
        self.assertEqual(self.notices().count("Can't share LGBF history"), 1)

    def test_spending_files_are_saved_and_a_failure_is_tried_again(self):
        self.assertIn("lfr: no new files", self.watch())
        self.spending = Check(outcome="failed")
        with self.assertRaises(CommandError):
            self.watch()
        with override_settings(COLLECT_SPENDING=False):
            self.watch()

    def test_linked_to_the_app_a_proved_rename_waits_for_a_person(self):
        with override_settings(GH_TOKEN="t"):
            (self.folder / "app-linked").touch()
            self.watch("--propose")
            self.rename("Ratio")
            self.watch("--propose")
            draft = RuleDraft.objects.get()
            self.assertEqual((draft.state, self.github.pulls), ("waiting", []))
            (question,) = draft.questions
            self.assertEqual((question["kind"], question["chosen"]), ("column", "Ratio"))
            part = {name: question[name] for name in ("family", "code", "kind", "name")}
            answer = part | {"action": "same", "target": "Ratio"}
            drafts.answer({"family": "lgbf", "action": "make", "answers": [answer]})
            self.watch("--propose", "--only=lgbf")
        self.assertEqual(RuleDraft.objects.get().state, "offered")
        self.assertIn("Chosen by a person", self.github.pulls[0]["body"])

    def test_a_change_is_offered_once_and_never_on_main(self):
        self.watch("--propose")
        self.assertEqual((list(self.github.branches), self.github.pulls), (["main"], []))
        self.assertEqual(self.notices(), ["Still watching"])

        self.rename("Score")
        self.assertIn("settled", self.watch())  # only says so
        self.assertEqual(list(self.github.branches), ["main"])
        self.watch("--propose")
        self.assertEqual(list(self.github.branches), ["main", "pack/lgbf-2"])
        files = self.github.files("pack/lgbf-2")
        self.assertEqual(list(files), ["packs/lgbf/1.json", "packs/lgbf/2.json"])
        made = packs.load(files["packs/lgbf/2.json"].encode(), "lgbf", 2)
        self.assertIn("Score", made["files"][REAL]["columns"]["value"])
        self.assertFalse(self.github.pulls[0]["draft"])
        self.assertEqual(self.notices()[-1], "LGBF rules no. 2 are ready")

        # The next day, or after the user closes it, nothing more happens.
        self.github.pulls = []
        self.watch("--propose")
        self.assertEqual((self.github.pulls, self.github.branches["main"]), ([], "c0"))

        # Once merged, the new pack is used although this image doesn't have it.
        self.github.branches["main"] = self.github.branches["pack/lgbf-2"]
        self.assertIn("rules no. 2 cover every file", self.watch("--propose"))
        self.assertEqual(packs.current(REAL)["number"], 2)

    def test_another_change_updates_the_same_pull_request(self):
        self.watch("--propose")
        self.rename("Score")
        self.watch("--propose")
        self.rename("Points")
        self.watch("--propose")
        self.assertEqual((self.github.count("pack/lgbf-2"), len(self.github.pulls)), (2, 1))
        self.assertIn("Points", self.github.pulls[0]["body"])

        # Someone else's work on the branch is never touched.
        mine = self.github.branches["pack/lgbf-2"]
        self.github.commits["hand"] = self.github.commits[mine] | {"parents": [mine]}
        self.github.branches["pack/lgbf-2"] = "hand"
        self.rename("Marks")
        self.assertIn("left alone", self.watch("--propose"))
        self.assertEqual(self.github.branches["pack/lgbf-2"], "hand")
        self.assertEqual(self.notices()[-1], "LGBF rules no. 2 need another look")

    def test_what_cant_be_settled_is_a_draft_that_says_so(self):
        self.watch("--propose")
        self.rename("Score")
        self.watch("--propose")
        self.versions[REAL] = as_csv([[*line[:4], *line[5:]] for line in table()])
        self.watch("--propose")
        (pull,) = self.github.pulls
        self.assertTrue(pull["draft"])
        self.assertIn("needs Claude", pull["title"])
        self.assertIn("Don't merge this yet", pull["body"])
        self.assertEqual(self.notices()[-1], "LGBF rules no. 2 need Claude")

    def test_a_failed_pull_request_is_tried_again(self):
        self.watch("--propose")
        self.rename("Score")
        self.github.broken = True
        with self.assertRaises(GitHubError):
            self.watch("--propose")
        self.github.broken = False
        self.assertIn("opened", self.watch("--propose"))
        self.assertEqual(self.github.count("pack/lgbf-2"), 1)

    def test_rules_newer_than_the_collector_stop_it_with_one_notice(self):
        newer = json.dumps(BASE | {"number": 2, "engine": 99})
        self.github.trees["t0"]["packs/lgbf/2.json"] = newer
        for _ in range(2):
            with self.assertRaisesMessage(CommandError, "rules no. 2"):
                self.watch("--propose")
        self.assertEqual(self.notices(), ["The collector needs updating"])

    def test_it_needs_a_token_to_propose(self):
        with override_settings(GH_TOKEN=""), self.assertRaises(CommandError):
            self.watch("--propose")

    def test_an_unreadable_file_is_kept_but_an_error_page_is_only_retried(self):
        self.watch("--propose")
        self.versions[REAL] = b"<html>Sorry</html>"
        with self.assertLogs(watch_sources.logger, "ERROR"), self.assertRaises(CommandError):
            self.watch("--propose")
        self.assertEqual(list(self.github.branches), ["main"])
        self.versions[REAL] = b"Code,Year\n"
        self.assertIn("NOT SETTLED: The file can't be read", self.watch())
        self.assertEqual(len(list((self.folder / "unread").iterdir())), 1)

    def test_a_week_without_the_site_and_new_files_are_told(self):
        self.watch()
        self.resources = listing() | {NEW_ID: {"id": NEW_ID, "name": "Extra", "url": "x"}}
        self.assertIn('New file: "Extra"', self.watch())
        self.assertNotIn("New file", self.watch())
        memory = self.folder / "watch.json"
        kept = json.loads(memory.read_text())
        kept["unreachable"] = {"lgbf list": {"since": "2026-01-01T00:00:00+00:00", "told": False}}
        memory.write_text(json.dumps(kept))
        with (
            patch.object(watch_sources, "fetch_resources", side_effect=OSError),
            self.assertLogs(watch_sources.logger, "ERROR"),
        ):
            for _ in range(2):
                with self.assertRaises(CommandError):
                    self.watch()
        self.assertEqual(self.notices().count("Can't check LGBF for new files"), 1)


class GitHubTests(TestCase):
    def test_the_token_goes_only_to_the_repo_and_never_in_an_error(self):
        asked = []

        class Opener:
            def open(self, request, timeout):
                asked.append(request)
                raise HTTPError(request.full_url, 403, "no", {}, None)

        with patch("silver.github.urllib.request.build_opener", return_value=Opener()):
            with self.assertRaises(GitHubError) as caught:
                GitHub("owner/repo", "secret-token").call("GET", "pulls")
        self.assertEqual(asked[0].full_url, "https://api.github.com/repos/owner/repo/pulls")
        self.assertNotIn("secret-token", str(caught.exception))
        with self.assertRaises(ValueError):
            GitHub("owner/repo/../../user", "x")


class CollectorTests(TestCase):
    def test_once_a_day_and_again_after_a_failure(self):
        class Stop(Exception):
            pass

        now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
        times = [now + timedelta(hours=h) for h in (0, 1, 3, 4, 16, 18)]
        ran = []

        def check(*args, **options):
            ran.append(clock())
            if len(ran) == 1:
                raise OSError("offline")

        moments = iter(times)
        current = [None]

        def tick():
            current[0] = next(moments, None)
            if current[0] is None:
                raise Stop
            return current[0]

        def clock():
            return current[0]

        with (
            tempfile.TemporaryDirectory() as folder,
            override_settings(DATA_DIR=folder, INGEST_TIME=time(5)),
            patch.object(run_collector, "call_command", check),
            patch.object(run_collector, "close_old_connections"),
            patch.object(run_collector.signal, "signal"),
            patch.object(run_collector.timezone, "now", tick),
            patch.object(run_collector.time, "sleep"),
            self.assertLogs(run_collector.logger, "ERROR"),
            self.assertRaises(Stop),
        ):
            call_command("run_collector")
        # At once, 3 hours after the failure, then the next day after 05:00.
        self.assertEqual(ran, [times[0], times[2], times[5]])
