"""The collector's watch on the other sources' tables (watch_tables.py)."""

from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from bronze.lfr import save_version

from . import packs, watch_tables
from .test_sources import COUNCILS

COUNCIL_NAMES = ["Fife", "Angus", "Moray", "Falkirk", "Stirling", "Highland"]
SPEC = {
    "title": "Pay", "about": "Test.", "files": ["test_file"],
    "area": {"names": ["Council"], "by": "name"},
    "period": {"names": ["Year"], "kind": "calendar"}, "lgbf_year": "same",
    "measures": {"pay": {"title": "Pay", "names": ["Pay"], "unit": "pounds"},
                 "jobs": {"title": "Jobs", "names": ["Jobs"]}},
}  # fmt: skip


def pack() -> dict:
    return {"source": "ashe", "number": 1, "made": "2026-12-22", "engine": 11, "why": "Test.",
            "councils": COUNCILS, "tables": {"pay": SPEC}}  # fmt: skip


def table(pay="Pay", names=COUNCIL_NAMES, extra="", shift=0) -> str:
    lines = [f"Council,Year,{pay},Jobs{',' + extra if extra else ''}"]
    for n, council in enumerate(names):
        for year in (2022, 2023):
            more = ",x" if extra else ""
            lines.append(f"{council},{year},{100 + n * 7 + year % 10 + shift},{n + 1}{more}")
    return "\n".join(lines) + "\n"


class WatchTablesTests(TestCase):
    def save(self, text, days_ago=0):
        save_version("test_file", text.encode(), "file.csv", url="https://example.org/file.csv",
                     modified="", now=timezone.now() - timedelta(days=days_ago))  # fmt: skip

    def draft(self):
        draft = watch_tables.draft_for(pack())
        watch_tables.compare_all(draft)
        return draft

    def test_nothing_changed_is_nothing_to_draft(self):
        self.save(table(), 2)
        self.save(table(shift=0))
        self.assertEqual(self.draft().findings, [])

    def test_a_renamed_column_is_settled_by_its_figures_and_a_new_one_left_out(self):
        self.save(table(), 2)
        self.save(table(pay="Median pay", extra="Notes"))
        draft = self.draft()
        self.assertTrue(draft.ready, draft.findings)
        spec = draft.content["tables"]["pay"]
        self.assertEqual(spec["measures"]["pay"]["names"], ["Pay", "Median pay"])
        self.assertEqual(spec["ignore"], ["Notes"])
        self.assertEqual(draft.content["number"], 2)
        watch_tables.finish(draft, pack(), "2026-12-23")
        self.assertEqual(draft.problems, [])  # it reads the version before as pack 1 did

    def test_a_renamed_column_whose_figures_differ_waits_for_a_person(self):
        self.save(table(), 2)
        self.save(table(pay="Median pay", shift=50))
        draft = self.draft()
        self.assertFalse(draft.ready)
        self.assertIn(("pay", "column", "pay"), draft.questions)
        self.assertEqual(draft.content["tables"]["pay"]["measures"]["pay"]["names"], ["Pay"])
        # A person's answer settles it.
        draft = watch_tables.draft_for(pack(), {("pay", "column", "pay"): "Median pay"})
        watch_tables.compare_all(draft)
        self.assertTrue(draft.ready, draft.findings)

    def test_a_new_spelling_of_a_council_is_settled_by_its_figures(self):
        self.save(table(), 2)
        self.save(table(names=["Fyfe", *COUNCIL_NAMES[1:]]))
        draft = self.draft()
        self.assertTrue(draft.ready, draft.findings)
        self.assertIn("Fyfe", draft.content["councils"]["Fife"])

    def test_a_table_that_cant_be_read_waits_for_a_person(self):
        self.save(table(), 2)
        self.save("Something else entirely\n1,2\n")
        draft = self.draft()
        self.assertFalse(draft.ready)
        self.assertIn("can't be read", draft.findings[0].what)

    def test_its_pull_request_names_the_source(self):
        from . import propose

        self.save(table(), 2)
        self.save(table(pay="Median pay"))
        text = propose.describe(self.draft())
        self.assertIn("Annual Survey of Hours and Earnings", text)
        self.assertIn('"Median pay" is the new name of "Pay"', text)

    def test_the_collector_watches_the_sources_it_is_told_to(self):
        from django.test import override_settings

        from .management.commands.watch_sources import watched

        self.assertEqual(len(watched()), 1 + len(packs.TABLES))
        with override_settings(COLLECT_SOURCES=["ccr", "ashe"]):
            self.assertEqual(watched(), ["lgbf", "ashe", "ccr"])
        with override_settings(COLLECT_SOURCES=["none"]):
            self.assertEqual(watched(), ["lgbf"])

    def test_all_shares_every_source_but_those_with_unclear_terms(self):
        from django.conf import settings
        from django.test import override_settings

        from bronze.history import FAMILIES

        from .management.commands.watch_sources import shared

        self.assertEqual(settings.SHARE_HISTORY, ["all"])  # the default
        self.assertEqual(set(shared()), set(FAMILIES) - {"ccr", "ci"})
        with override_settings(SHARE_HISTORY=["all", "ccr", "ci"]):
            # The Care Inspectorate's files hold personal details: never shared, even named.
            self.assertEqual(set(shared()), set(FAMILIES) - {"ci"})
        with override_settings(SHARE_HISTORY=["none"]):
            self.assertEqual(shared(), [])
        with override_settings(SHARE_HISTORY=["lfr"]):
            self.assertEqual(shared(), ["lfr"])
