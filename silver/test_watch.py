"""The watcher, tried on altered copies of a file: settled by proof, or left for a person."""

import csv
import io
import json
import os
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from accounts.models import Outbox
from bronze import ingest as ingest_module
from bronze.sources import SOURCES
from bronze.tests import run

from . import packs, propose, watch
from .management.commands import watch_sources
from .test_checks import COLUMNS, rows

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


@override_settings(NTFY_URL="https://ntfy.example/topic", LOGGING_CONFIG=None)
class CommandTests(TestCase):
    """The whole command, with a local repository and a stand-in for GitHub's `gh`."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.remote, self.repo = self.folder / "remote.git", self.folder / "repo"
        self.git(self.folder, "init", "--quiet", "--bare", "-b", "main", str(self.remote))
        self.git(self.folder, "clone", "--quiet", str(self.remote), str(self.repo))
        for name, value in (("user.name", "Test"), ("user.email", "test@example.com")):
            self.git(self.repo, "config", name, value)
        path = self.repo / "packs" / "lgbf" / "1.json"
        path.parent.mkdir(parents=True)
        path.write_bytes((packs.BUILT_IN / "lgbf" / "1.json").read_bytes())
        self.git(self.repo, "checkout", "--quiet", "-B", "main")
        self.git(self.repo, "add", ".")
        self.git(self.repo, "commit", "--quiet", "-m", "First")
        self.git(self.repo, "push", "--quiet", "origin", "main")
        self.git(self.repo, "fetch", "--quiet")

        self.calls, self.open = [], []
        real_run = propose.run

        def fake(repo, *command, **options):
            if command[0] != "gh":
                return real_run(repo, *command, **options)
            self.calls.append((command, options.get("stdin") or ""))
            if command[2] == "list":
                return json.dumps(self.open)
            return "https://github.com/x/y/pull/1"

        self.versions = {source.key: None for source in SOURCES}
        self.versions[REAL] = as_csv(table())
        self.resources = listing()
        for target, name, value in (
            (propose, "run", fake),
            (watch_sources, "fetch_resources", lambda: self.resources),
            (watch_sources, "send_waiting", lambda: 0),
            (watch_sources, "SOURCES", SOURCES[:1]),
            (ingest_module, "fetch", lambda url: self.versions[REAL]),
            (watch_sources, "fetch", lambda url: self.versions[REAL]),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def git(self, folder, *command):
        env = os.environ | {"GIT_CONFIG_GLOBAL": "/dev/null"}
        done = subprocess.run(
            ["git", *command], cwd=folder, check=True, capture_output=True, text=True, env=env
        )
        return done.stdout.strip()

    def watch(self, *flags):
        out = io.StringIO()
        with override_settings(DATA_DIR=self.folder, BASE_DIR=self.repo):
            call_command("watch_sources", *flags, stdout=out)
        return out.getvalue()

    def branches(self):
        return self.git(self.remote, "for-each-ref", "--format=%(refname:short)").split()

    def notices(self):
        return list(Outbox.objects.order_by("pk").values_list("subject", flat=True))

    def rename(self, name):
        self.versions[REAL] = as_csv(renamed(table(), LA_IndicatorReal=name))

    def test_a_change_is_offered_once_and_never_on_main(self):
        self.watch("--propose")
        main = self.git(self.remote, "rev-parse", "main")
        self.assertEqual((self.branches(), self.calls), (["main"], []))
        self.assertEqual(self.notices(), ["Still watching"])

        self.rename("Score")
        self.assertIn("settled", self.watch())  # only says so
        self.assertEqual(self.branches(), ["main"])
        self.watch("--propose")
        self.assertEqual(self.branches(), ["main", "pack/lgbf-2"])
        made = json.loads(self.git(self.remote, "show", "pack/lgbf-2:packs/lgbf/2.json"))
        self.assertIn("Score", packs.validate(made)["files"][REAL]["columns"]["value"])
        changed = self.git(self.remote, "diff", "--name-only", "main", "pack/lgbf-2")
        self.assertEqual(changed, "packs/lgbf/2.json")
        self.assertNotIn("--draft", self.calls[-1][0])
        self.assertEqual(self.notices()[-1], "LGBF rules no. 2 are ready")

        # The next day, or after the user closes it, nothing more happens.
        count = len(self.calls)
        self.watch("--propose")
        self.assertEqual(len(self.calls), count)
        self.assertEqual(self.git(self.remote, "rev-parse", "main"), main)

    def test_another_change_updates_the_same_pull_request(self):
        self.watch("--propose")
        self.rename("Score")
        self.watch("--propose")
        self.open = [{"url": "https://github.com/x/y/pull/1", "isDraft": False}]
        self.rename("Points")
        self.watch("--propose")
        self.assertEqual(self.git(self.remote, "rev-list", "--count", "main..pack/lgbf-2"), "2")
        self.assertEqual(self.calls[-1][0][2], "edit")

        # Someone else's work on the branch is never touched.
        self.git(self.repo, "fetch", "--quiet", "origin", "pack/lgbf-2")
        self.git(self.repo, "checkout", "--quiet", "FETCH_HEAD")
        self.git(self.repo, "commit", "--quiet", "--allow-empty", "-m", "By hand")
        self.git(self.repo, "push", "--quiet", "origin", "HEAD:pack/lgbf-2")
        self.rename("Marks")
        self.assertIn("left alone", self.watch("--propose"))
        self.assertEqual(
            self.git(self.remote, "log", "-1", "--format=%s", "pack/lgbf-2"), "By hand"
        )
        self.assertEqual(self.notices()[-1], "LGBF rules no. 2 need another look")

    def test_what_cant_be_settled_is_a_draft_that_says_so(self):
        self.watch("--propose")
        self.versions[REAL] = as_csv([[*line[:4], *line[5:]] for line in table()])
        self.watch("--propose")
        command, body = self.calls[-1]
        self.assertIn("--draft", command)
        self.assertIn("Don't merge this yet", body)
        self.assertEqual(self.notices()[-1], "LGBF rules no. 2 need Claude")

    def test_a_failed_pull_request_is_tried_again(self):
        self.watch("--propose")
        self.rename("Score")
        working = propose.run

        def broken(repo, *command, **options):
            if command[0] == "gh":
                raise RuntimeError("GitHub is down")
            return working(repo, *command, **options)

        with patch.object(propose, "run", broken), self.assertRaises(RuntimeError):
            self.watch("--propose")
        self.assertIn("opened", self.watch("--propose"))
        self.assertEqual(self.git(self.remote, "rev-list", "--count", "main..pack/lgbf-2"), "1")

    def test_an_unreadable_file_is_kept_but_an_error_page_is_only_retried(self):
        self.watch("--propose")
        self.versions[REAL] = b"<html>Sorry</html>"
        with self.assertLogs(watch_sources.logger, "ERROR"), self.assertRaises(CommandError):
            self.watch("--propose")
        self.assertEqual(self.branches(), ["main"])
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
