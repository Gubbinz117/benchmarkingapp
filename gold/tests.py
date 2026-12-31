import json
import os
from unittest.mock import patch

from django.conf import settings
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from accounts.testing import SignedIn
from silver import enrich as enrich_module
from silver.enrich import enrich_stale, save_edits
from silver.models import Enrichment, IndicatorInfo, IndicatorValue

from . import runner
from .flow import FlowError, check, clean
from .formula import FormulaError, evaluate, parse
from .formula import check as check_formula
from .ipynb import from_ipynb, to_ipynb
from .models import Dataset, Notebook, Run
from .runner import Results, RunError, execute, queue, queue_stale, recover, run_next


def add_silver():
    IndicatorInfo.objects.create(source_row=1, code="X1", title="Test", ranking_type="Ascending")
    for council, value in (("Angus", 1.0), ("Fife", 2.0)):
        IndicatorValue.objects.create(
            source_row=1,
            price_basis="cash",
            code="X1",
            local_authority=council,
            year="2020-21",
            value=value,
        )
    with patch.object(enrich_module, "logger"):
        enrich_stale()


def flow_of(*blocks, lines=None):
    """A flow of blocks given as (kind, settings), each fed by the one before."""
    made = [
        {"id": f"b{number}", "kind": kind, "x": 0, "y": number * 100, "settings": settings}
        for number, (kind, settings) in enumerate(blocks, 1)
    ]
    if lines is None:
        lines = [
            {"from": f"b{number}", "port": "out", "to": f"b{number + 1}", "input": 0}
            for number in range(1, len(blocks))
        ]
    return clean({"blocks": made, "lines": lines})


READ = ("read", {"table": "indicator_values", "price_basis": "cash"})


class NotebookSandboxTests(SignedIn, TransactionTestCase):
    """Notebooks no longer run, but their kernel is the hardest test of the sandbox that flows,
    report templates and PDFs rely on. Not in a transaction: the silver copy is a separate database.
    """

    def setUp(self):
        super().setUp()
        add_silver()
        self.other = User.objects.create(username="other")
        patcher = patch.object(runner, "NOTEBOOKS_RUN", True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_cells(self, *sources, notebook=None, owner=None):
        cells = [{"kind": "code", "source": source} for source in sources]
        if notebook is None:
            notebook = Notebook.objects.create(owner=owner or self.user, name="Test")
        notebook.cells = cells
        notebook.save()
        run = queue(notebook)
        with patch.object(runner, "logger"):
            execute(run)
        run.refresh_from_db()
        return run

    def test_makes_datasets_from_the_owners_own_layer(self):
        save_edits(self.user, {"X1": {"aim": "higher"}})
        self.assertEqual(queue_stale(), 0)  # more edits may follow
        self.settle()
        code = (
            'best = load("indicator_values", scot_rank=1)\n'
            'save(best[["local_authority", "value"]], "Best")\nprint("hi")\nbest[["value"]]'
        )
        run = self.run_cells(code)
        self.assertEqual((run.state, run.error), ("done", ""))
        self.assertEqual(run.outputs["0"]["text"], "hi\n")
        self.assertEqual(runner.table_columns(IndicatorValue)[:2], ["price_basis", "code"])
        self.assertEqual(run.outputs["0"]["table"]["rows"], [["2"]])
        dataset = run.notebook.datasets.get()
        self.assertEqual((list(dataset.rows()), dataset.row_count), ([["Fife", "2.0"]], 1))
        self.assertEqual([column["number"] for column in dataset.columns], [False, True])

        theirs = self.run_cells(code, owner=self.other).notebook.datasets.get()
        self.assertEqual(list(theirs.rows()), [["Angus", "1.0"]])

    def test_failure_keeps_the_last_good_dataset(self):
        notebook = self.run_cells('save(load("indicators")[["code"]], "Codes")').notebook
        run = self.run_cells("a = 1\na / 0", "print('never')", notebook=notebook)
        self.assertEqual(run.state, "failed")
        self.assertIn("line 2", run.outputs["0"]["error"])
        self.assertIn("ZeroDivisionError", run.outputs["0"]["error"])
        self.assertNotIn("kernel.py", run.outputs["0"]["error"])
        self.assertEqual(list(run.outputs), ["0"])
        self.assertEqual(notebook.datasets.get().name, "Codes")
        run = self.run_cells('save(load("indicators")[["code"]], "New")', notebook=notebook)
        self.assertEqual(notebook.datasets.get().name, "New")

    def test_code_cant_reach_anything_else(self):
        secret = settings.BASE_DIR / "manage.py"
        attempts = {
            "read": f"open({str(secret)!r}).read()",
            "list": f"__import__('os').listdir({str(settings.BASE_DIR)!r})",
            "environment": f"open('/proc/{os.getpid()}/environ').read()",
            "write": "open('x', 'w')",
            "write elsewhere": "open('/tmp/x', 'w')",
            "chmod": f"__import__('os').chmod({str(secret)!r}, 0o600)",
            "delete": f"__import__('os').remove({str(secret)!r})",
            "touch": f"__import__('os').utime({str(secret)!r})",
            "tcp": "__import__('socket').socket()",
            "udp": "__import__('socket').socket(type=2)",
            "signal": f"__import__('os').kill({os.getpid()}, 0)",
            "fork": "__import__('os').fork()",
            "program": "__import__('subprocess').run(['/bin/true'])",
            "limits": f"__import__('resource').prlimit({os.getpid()}, 7, (1, 1))",
            "more memory": "r=__import__('resource'); r.setrlimit(r.RLIMIT_DATA, (-1, -1))",
        }
        code = "blocked = {}\n"
        for name, attempt in attempts.items():
            code += (
                f"try:\n    {attempt}\n    blocked[{name!r}] = 'WORKED'\n"
                f"except (OSError, ValueError) as error:\n    blocked[{name!r}] = 'blocked'\n"
            )
        code += (
            "import os\nprint({n: w for n, w in blocked.items() if w != 'blocked'}, len(blocked))"
        )
        code += "\nprint(sorted(k for k in os.environ if 'SECRET' in k or 'TOKEN' in k))"
        run = self.run_cells(code)
        self.assertEqual(run.outputs["0"].get("error", ""), "")
        self.assertEqual(run.outputs["0"]["text"], f"{{}} {len(attempts)}\n[]\n")
        # Threads still work.
        run = self.run_cells(
            "import threading\nt = threading.Thread(target=print, args=[5])\nt.start()\nt.join()"
        )
        self.assertEqual(run.outputs["0"]["text"], "5\n")

    def test_limits(self):
        with patch.object(runner, "TIME_LIMIT", 2):
            run = self.run_cells("while True: pass")
        self.assertEqual(run.state, "failed")
        self.assertRegex(run.error, "seconds|early")
        run = self.run_cells("kept = []\nwhile True: kept.append(bytearray(10**7))")
        self.assertIn("more memory", run.outputs["0"]["error"])
        run = self.run_cells("print('x' * 10**6)")
        self.assertEqual(len(run.outputs["0"]["text"]), 20_000)
        run = self.run_cells('save(load("indicators")[["code", "code"]], "Twice")')
        self.assertIn("same name", run.outputs["0"]["error"])

    def test_wont_run_without_the_sandbox(self):
        with patch.object(runner, "KERNEL", runner.KERNEL.with_name("missing.py")):
            self.assertIn("ended early", self.run_cells("1").error)
        with patch.object(runner, "logger"), self.assertRaisesMessage(RunError, "turned off"):
            Results().feed(b'{"type": "refused", "reason": "old kernel"}\n')

    def settle(self):
        Enrichment.objects.update(built_at=timezone.now() - runner.SETTLE)

    def test_stopping_and_restarting(self):
        notebook = Notebook.objects.create(
            owner=self.user, name="Slow", cells=[{"kind": "code", "source": "while True: pass"}]
        )
        run = queue(notebook)
        real = runner.subprocess.Popen

        def start_then_stop(*args, **options):
            process = real(*args, **options)
            self.client.post(f"/flows/{notebook.pk}/stop")
            return process

        with patch.object(runner.subprocess, "Popen", start_then_stop):
            with patch.object(runner, "logger"):
                execute(run)
        run.refresh_from_db()
        self.assertEqual(run.state, "stopped")
        Run.objects.filter(pk=run.pk).update(state="running")
        recover()
        run.refresh_from_db()
        self.assertEqual(run.state, "failed")


class ResultTests(TestCase):
    def test_bad_messages_are_refused(self):
        for message in (b"not json\n", b'{"type": "dataset"}\n', b"[]\n"):
            with self.assertRaises((ValueError, KeyError, TypeError)):
                Results().feed(message)
        with self.assertRaisesMessage(RunError, "too big"):
            Results().feed(
                b'{"type": "dataset", "name": "a", "columns": [], "rows": 1, "bytes": 999999999}\n'
            )


class FlowRunTests(SignedIn, TransactionTestCase):
    def setUp(self):
        super().setUp()
        add_silver()
        self.other = User.objects.create(username="other")

    def run_flow(self, flow, owner=None, notebook=None, upto=""):
        if notebook is None:
            notebook = Notebook.objects.create(owner=owner or self.user, name="Flow", flow=flow)
        notebook.flow = flow
        notebook.save()
        run = queue(notebook, upto=upto)
        with patch.object(runner, "logger"):
            execute(run)
        run.refresh_from_db()
        return run

    def test_every_ready_made_flow_runs(self):
        from gold.recipes import recipes

        IndicatorValue.objects.filter(code="X1").update(price_basis="real", family_group="2")
        for key, (_, _, flow) in recipes("Fife").items():
            run = self.run_flow(clean(flow))
            self.assertEqual(run.state, "done", (key, run.error, run.outputs))
            self.assertTrue(run.notebook.datasets.exists(), key)
        self.user.council = "Fife"
        self.user.save()
        answer = self.client.post(reverse("notebooks"), {"start": "family_gap", "name": ""})
        made = Notebook.objects.latest("id")
        self.assertRedirects(answer, reverse("notebook", args=[made.pk]))
        self.assertEqual(made.name, "Fife against its family group's median")

    def test_council_spending_is_read_only_by_flows_that_ask_for_it(self):
        from silver.models import CouncilSpending

        for area, amount in (("Education", 5), ("Roads and transport", 7)):
            CouncilSpending.objects.create(
                workbook="lfr_2024-25_05", local_authority="Fife", year="2024-25",
                service_area=area, service_code=area, service=area, measure_code="gross",
                measure="Gross", unit="£000", amount=amount, comparable_amount=amount,
                service_is_total=False, measure_is_total=True,
            )  # fmt: skip

        def flow(**settings):
            return {
                "blocks": [
                    {"id": "b1", "kind": "read", "settings": settings, "x": 0, "y": 0},
                    {"id": "b2", "kind": "save", "settings": {"name": "Out"}, "x": 0, "y": 0},
                ],
                "lines": [{"from": "b1", "port": "out", "to": "b2", "input": "in"}],
            }

        for area, expected in (("", 2), ("Education", 1)):
            run = self.run_flow(flow(table="council_spending", service_area=area))
            self.assertEqual(run.state, "done", (run.error, run.outputs))
            self.assertEqual(run.notebook.datasets.get().row_count, expected)
        run = self.run_flow(flow(table="council_spending", service_area="Nothing"))
        self.assertEqual(run.state, "failed")
        with patch.object(runner, "write_extract", wraps=runner.write_extract) as wrote:
            self.run_flow(flow(table="indicators"))
        self.assertFalse(wrote.call_args.args[2])

    def test_a_flow_reads_another_sources_table_with_its_breakdowns(self):
        from silver.models import SourceTable, SourceValue

        table = SourceTable.objects.create(
            source="ci", key="ci.services", title="Care services", period_kind="month",
            dims={"service": {"title": "Service"}, "measure": {"title": "Odd name"}},
            measures={"lowest": {"title": "Lowest grade", "unit": "number"}},
            built_at=timezone.now(),
        )  # fmt: skip
        for area, number, grade in (("Fife", "CS1", 5), ("Fife", "CS2", 3), ("Angus", "CS3", 4)):
            SourceValue.objects.create(
                table=table, area=area, area_type="council", period="2026-11", measure="lowest",
                dims={"service": number, "measure": "x"}, value=grade,
            )  # fmt: skip
        flow = flow_of(
            ("read", {"table": "source", "source_table": "ci.services"}),
            ("filter", {"match": "all", "conditions": [
                {"column": "area", "test": "=", "value": "Fife"}]}),
            ("save", {"name": "Fife services", "descriptions": {}}),
        )  # fmt: skip
        run = self.run_flow(flow)
        self.assertEqual(run.state, "done", (run.error, run.outputs))
        dataset = run.notebook.datasets.get()
        self.assertEqual(dataset.row_count, 2)
        names = [column["name"] for column in dataset.columns]
        self.assertIn("service", names)
        self.assertIn("measure_breakdown", names)  # never hides the measure column
        import gzip

        text = gzip.decompress(dataset.content).decode()
        self.assertIn("November 2026", text)
        self.assertIn("CS2", text)
        before = runner.inputs_key(self.user, flow)
        SourceTable.objects.filter(pk=table.pk).update(built_at=timezone.now())
        self.assertNotEqual(runner.inputs_key(self.user, flow), before)  # rebuilt: run again
        bad = flow_of(("read", {"table": "source", "source_table": "ci.gone"}))
        self.assertEqual(self.run_flow(bad).state, "failed")

    def test_figures_carry_their_period_in_words(self):
        IndicatorValue.objects.create(
            source_row=1, price_basis="cash", code="ECON12a", local_authority="Fife",
            year="2024-25", value=3, period="2025-03", period_kind="month", period_basis="proved",
        )  # fmt: skip
        enrich_stale()
        run = self.run_flow(flow_of(
            ("read", {"table": "indicator_values", "price_basis": ""}),
            ("save", {"name": "Figures", "descriptions": {}}),
        ))  # fmt: skip
        self.assertEqual(run.state, "done", (run.error, run.outputs))
        import gzip

        text = gzip.decompress(run.notebook.datasets.get().content).decode()
        self.assertIn("period_shown", text.splitlines()[0])
        self.assertIn("March 2025", text)

    def test_new_spending_reruns_only_flows_that_read_it(self):
        def flow(table):
            return {"blocks": [{"id": "b1", "kind": "read", "settings": {"table": table}}]}

        reads, other = flow("council_spending"), flow("indicators")
        before = [runner.inputs_key(self.user, item) for item in (reads, other)]
        with patch.object(runner, "spending_key", return_value="99"):
            after = [runner.inputs_key(self.user, item) for item in (reads, other)]
        self.assertNotEqual(before[0], after[0])
        self.assertEqual(before[1], after[1])
        self.assertLessEqual(len(after[0]), 64)

    def test_notebooks_no_longer_run(self):
        notebook = Notebook.objects.create(
            owner=self.user, name="Old", cells=[{"kind": "code", "source": "1"}]
        )
        run = queue(notebook)
        with patch.object(runner, "logger"):
            execute(run)
        run.refresh_from_db()
        self.assertEqual(
            (run.state, run.error),
            ("failed", "Notebooks no longer run. Rebuild this one as a flow."),
        )
        self.assertEqual(queue_stale(), 0)

    def test_makes_datasets_from_the_owners_own_layer(self):
        save_edits(self.user, {"X1": {"aim": "higher"}})
        flow = flow_of(
            READ,
            (
                "filter",
                {
                    "match": "all",
                    "conditions": [{"column": "scot_rank", "test": "=", "value": "1"}],
                },
            ),
            ("calculate", {"name": "label", "formula": 'local_authority & ": " & fixed(value, 1)'}),
            ("select", {"mode": "keep", "columns": ["local_authority", "value", "label"]}),
            ("save", {"name": "Best", "descriptions": {"value": "The value"}}),
        )
        run = self.run_flow(flow)
        self.assertEqual((run.state, run.error), ("done", ""))
        self.assertEqual(run.outputs["b1"]["outputs"]["out"]["rows_total"], 2)
        self.assertEqual(run.outputs["b3"]["outputs"]["out"]["rows"][0][-1], "Fife: 2.0")
        dataset = run.notebook.datasets.get()
        self.assertEqual(
            (list(dataset.rows()), dataset.row_count), ([["Fife", "2.0", "Fife: 2.0"]], 1)
        )
        self.assertEqual(
            dataset.columns[1], {"name": "value", "number": True, "description": "The value"}
        )
        # Another person's flow reads their own layer, where the aim is unset.
        theirs = self.run_flow(flow, owner=self.other).notebook.datasets.get()
        self.assertEqual(list(theirs.rows()), [["Angus", "1.0", "Angus: 1.0"]])

    def test_failure_keeps_the_last_good_dataset_and_says_where(self):
        notebook = self.run_flow(
            flow_of(("read", {"table": "indicators"}), ("save", {"name": "Codes"}))
        ).notebook
        broken = flow_of(("read", {"table": "indicators"}), ("save", {"name": "bad/name"}))
        run = self.run_flow(broken, notebook=notebook)
        self.assertEqual(run.state, "failed")
        self.assertIn("Save dataset", run.error)
        self.assertEqual(notebook.datasets.get().name, "Codes")

    def test_showing_one_block_saves_nothing(self):
        flow = flow_of(
            READ,
            ("rank", {"column": "value", "best": "lowest", "within": [], "name": "r"}),
            ("save", {"name": "Ranks"}),
        )
        run = self.run_flow(flow, upto="b2")
        self.assertEqual(run.state, "done")
        self.assertEqual(set(run.outputs), {"b1", "b2"})
        self.assertFalse(run.notebook.datasets.exists())
        self.assertEqual(queue_stale(), 0)  # a look at one block isn't a run

    def test_reads_other_flows_datasets(self):
        first = self.run_flow(flow_of(READ, ("save", {"name": "All"}))).notebook
        first.name = "First"
        first.save()
        second = flow_of(
            ("read", {"table": "dataset", "dataset": "First / All"}),
            ("group", {"by": [], "measures": [{"how": "sum", "column": "value", "name": "total"}]}),
            ("save", {"name": "Total"}),
        )
        run = self.run_flow(second)
        self.assertEqual(run.error, "")
        self.assertEqual(list(run.notebook.datasets.get().rows()), [["3.0"]])
        # Nobody else's datasets can be read.
        theirs = self.run_flow(second, owner=self.other)
        self.assertEqual(theirs.state, "failed")

    def test_runs_again_when_the_owners_layer_changes(self):
        notebook = self.run_flow(
            flow_of(("read", {"table": "indicators"}), ("save", {"name": "Aim"}))
        ).notebook
        Notebook.objects.create(owner=self.user, name="Never run", flow=notebook.flow)
        save_edits(self.user, {"X1": {"aim": "higher"}})
        self.assertEqual(queue_stale(), 0)  # more edits may follow
        Enrichment.objects.update(built_at=timezone.now() - runner.SETTLE)
        self.assertEqual((queue_stale(), queue_stale()), (1, 0))
        with patch.object(runner, "logger"):
            self.assertTrue(run_next())
        self.assertTrue(notebook.runs.first().automatic)

    def test_ready_made_flow_makes_what_the_notebook_did(self):
        from reports import starter

        IndicatorInfo.objects.update(family_grouping="Other services")
        IndicatorValue.objects.update(family_group="Least Deprived", numerator=1.0, denominator=2.0)
        for council, value in (("Angus", 3.0), ("Fife", 4.0)):
            IndicatorValue.objects.create(
                source_row=2,
                price_basis="cash",
                code="X1",
                local_authority=council,
                year="2021-22",
                value=value,
                family_group="Least Deprived",
                numerator=value,
                denominator=1.0,
            )
        Enrichment.objects.all().delete()  # work everything out again
        with patch.object(enrich_module, "logger"):
            enrich_stale()
        # A calendar year the LGBF labels as a split year
        IndicatorValue.objects.filter(year="2021-22").update(
            period="2022", period_kind="calendar", period_basis="proved"
        )

        with patch.object(runner, "NOTEBOOKS_RUN", True):
            cells = starter.cells("Fife")
            cells[1]["source"] = cells[1]["source"].replace('BASIS = "real"', 'BASIS = "cash"')
            old = Notebook.objects.create(owner=self.user, name="Old", cells=cells)
            run = queue(old)
            with patch.object(runner, "logger"):
                execute(run)
        new = self.run_flow(starter.ready_flow("Fife", basis="cash")).notebook
        self.assertEqual((old.runs.first().error, new.runs.first().error), ("", ""))
        made = {item.name: list(item.rows()) for item in new.datasets.all()}
        self.assertEqual(made, {item.name: list(item.rows()) for item in old.datasets.all()})
        self.assertEqual(sorted(made), sorted(starter.OUTPUTS))
        latest = new.datasets.get(name="Latest")
        row = dict(zip([c["name"] for c in latest.columns], list(latest.rows())[0], strict=True))
        self.assertEqual(
            (row["year"], row["lgbf_year"], row["year_note"]), ("2022", "2021-22", "2022")
        )


class EngineTests(TestCase):
    def test_formulas(self):
        import pandas

        columns = {"value": "number", "name": "text", "on": "flag", "Long name": "number"}
        frame = pandas.DataFrame(
            {
                "value": [1.0, None, 2.5],
                "name": ["a", None, "Bc"],
                "on": [True, False, True],
                "Long name": [1, 2, 3],
            }
        )
        cases = {
            'if(value > 1, "big", "small")': ["small", "small", "big"],
            "round(value * 2, 0) + [Long name]": [3.0, None, 8.0],
            'blank_to(name, "-") & "!"': ["a!", "-!", "Bc!"],
            "value / 0": [None, None, None],
            "not on and is_blank(name) = false": [False, False, False],
            "case(value >= 2, 2, value >= 1, 1, 0)": [1.0, 0.0, 2.0],
            'first_year("2024-25") - 1': [2023.0] * 3,
            "round(2.5, 0) - round(-2.5, 0)": [6.0] * 3,
        }
        for text, expected in cases.items():
            found = evaluate(parse(text), frame).tolist()
            found = [None if item != item else item for item in found]
            self.assertEqual(found, expected, text)
            check_formula(parse(text), columns)
        for text, message in (
            ("valu", "Did you mean value"),
            ("if(value, 1, 2)", "true or false"),
            ('"a" + 1', "numbers on both sides"),
            ("value >", "at character 8"),
            ("__import__('os')", "No function"),
            ("value.real", "Unexpected"),
            ("(" * 50 + "1" + ")" * 50, "too deeply"),
        ):
            with self.assertRaisesMessage(FormulaError, message):
                check_formula(parse(text), columns)

    def test_bad_flows_are_refused(self):
        good = {"blocks": [{"id": "b1", "kind": "read", "settings": {}}], "lines": []}
        self.assertEqual(clean(json.dumps(good))["blocks"][0]["x"], 0.0)
        bad = [
            "nope",
            {"blocks": [{"id": "x1", "kind": "read"}]},
            {"blocks": [{"id": "b1", "kind": "python"}]},
            {"blocks": [{"id": "b1", "kind": "read"}, {"id": "b1", "kind": "read"}]},
            {
                "blocks": [{"id": "b1", "kind": "filter"}, {"id": "b2", "kind": "filter"}],
                "lines": [{"from": "b1", "to": "b2"}, {"from": "b2", "to": "b1"}],
            },
            {
                "blocks": [
                    {"id": "b1", "kind": "read"},
                    {"id": "b2", "kind": "read"},
                    {"id": "b3", "kind": "filter"},
                ],
                "lines": [{"from": "b1", "to": "b3"}, {"from": "b2", "to": "b3"}],
            },
            {
                "blocks": [{"id": "b1", "kind": "save"}, {"id": "b2", "kind": "filter"}],
                "lines": [{"from": "b1", "to": "b2"}],
            },
            {"blocks": [{"id": f"b{n}", "kind": "read"} for n in range(200)]},
        ]
        for flow in bad:
            with self.assertRaises(FlowError, msg=str(flow)[:80]):
                clean(flow)

    def test_checks_columns_before_running(self):
        known = {
            "tables": {"indicator_values": {"code": "text", "value": "number"}},
            "datasets": {},
            "councils": [],
            "last": {},
        }
        flow = flow_of(
            ("read", {"table": "indicator_values", "price_basis": "real"}),
            ("calculate", {"name": "double", "formula": "value * 2"}),
            ("select", {"mode": "keep", "columns": ["code", "missing"]}),
            ("save", {"name": "Out"}),
        )
        found = check(flow, known)
        self.assertEqual(
            found["b2"]["columns"]["out"],
            [["code", "text"], ["value", "number"], ["double", "number"]],
        )
        self.assertIn("missing", found["b3"]["error"])
        self.assertEqual(found["b4"]["error"], "Fix the block before this one first.")
        unjoined = flow_of(("join", {"how": "left", "pairs": []}), lines=[])
        self.assertIn("left table", check(unjoined, known)["b1"]["error"])


class PageTests(SignedIn, TestCase):
    def create(self, **data):
        self.client.post("/flows/", data)
        return Notebook.objects.latest("pk")

    def save(self, notebook, flow=None, **more):
        notebook.refresh_from_db()
        body = {
            "flow": flow or notebook.flow,
            "name": notebook.name,
            "version": notebook.updated_at.isoformat(),
        }
        return self.client.post(
            f"/flows/{notebook.pk}/save", json.dumps(body | more), content_type="application/json"
        )

    def test_create_edit_and_queue(self):
        add_silver()
        notebook = self.create(name="Mine")
        url = f"/flows/{notebook.pk}/"
        page = self.client.get(url)
        self.assertContains(page, "flow-data")
        self.assertContains(page, "Indicator values")
        answer = self.save(notebook, name="Renamed", keep_updated=False)
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(answer.json()["blocks"]["b2"]["error"], "")
        notebook.refresh_from_db()
        self.assertEqual((notebook.name, notebook.keep_updated), ("Renamed", False))
        stale = self.client.post(
            f"/flows/{notebook.pk}/save",
            json.dumps({"flow": notebook.flow, "version": "old"}),
            content_type="application/json",
        )
        self.assertEqual(stale.status_code, 409)
        looped = dict(notebook.flow, lines=[*notebook.flow["lines"], {"from": "b2", "to": "b1"}])
        self.assertEqual(self.save(notebook, looped).status_code, 400)
        self.assertEqual(
            self.client.post(
                f"/flows/{notebook.pk}/save", "{", content_type="application/json"
            ).status_code,
            400,
        )
        self.assertTrue(self.save(notebook, run=True, upto="b1").json()["run"]["active"])
        self.assertEqual(notebook.runs.get().upto, "b1")
        self.assertTrue(self.client.get(url + "status").json()["run"]["active"])
        self.assertEqual(self.client.get(url + "blocks/b1").json(), {"missing": True})
        self.client.post(url + "delete")
        self.assertFalse(Notebook.objects.exists())

    def test_ready_made_start(self):
        add_silver()
        self.user.council = "Fife"
        self.user.save()
        notebook = self.create(name="Report", start="ready")
        self.assertEqual(notebook.flow["blocks"][0]["settings"]["council"], "Fife")

    def test_old_notebooks_are_read_only_and_can_be_rebuilt(self):
        from reports import starter

        cells = [
            {"kind": "text", "source": "<b>x</b>"},
            {"kind": "code", "source": "save(x, 'Mine')"},
        ]
        old = Notebook.objects.create(owner=self.user, name="Old", cells=cells)
        old.datasets.create(
            name="Mine",
            columns=[{"name": "a", "number": False}],
            row_count=0,
            content=b"",
            created_at=timezone.now(),
        )
        url = f"/flows/{old.pk}/"
        page = self.client.get(url)
        self.assertContains(page, "can't run")
        self.assertNotContains(page, "<b>x</b>")
        self.assertEqual(self.client.post(url + "run").status_code, 404)
        self.assertEqual(self.save(old, {"blocks": [], "lines": []}).status_code, 404)
        self.assertRedirects(
            self.client.get(f"/notebooks/{old.pk}/"), url, fetch_redirect_response=False
        )
        self.client.post(url + "rebuild")
        old.refresh_from_db()
        self.assertEqual([block["kind"] for block in old.flow["blocks"]], ["read", "save"])
        self.assertEqual(old.datasets.count(), 1)  # until the flow runs
        ready = Notebook.objects.create(
            owner=self.user, name="Report data", cells=starter.cells("Fife")
        )
        self.client.post(f"/flows/{ready.pk}/rebuild")
        ready.refresh_from_db()
        self.assertEqual(ready.flow, starter.ready_flow("Fife"))
        self.assertEqual(ready.runs.count(), 1)

    def test_ipynb_still_converts(self):
        cells = [{"kind": "text", "source": "# Hi\nthere"}, {"kind": "code", "source": "a = 'é'"}]
        self.assertEqual(from_ipynb(to_ipynb(cells).encode()), cells)

    def test_datasets_show_download_and_stay_private(self):
        notebook = self.create(name="Mine")
        results = Results()
        body = "name,n\n" + "".join(f"<i>{n}</i>,{n}\n" for n in range(150))
        header = {
            "type": "dataset",
            "name": "Numbers £",
            "columns": [
                {"name": "name", "number": False, "description": "<b>Who</b>"},
                {"name": "n", "number": True},
            ],
            "rows": 150,
            "bytes": len(body),
        }
        message = (
            json.dumps(header).encode() + b"\n" + body.encode() + b'{"type":"end","ok":true}\n'
        )
        for start in range(0, len(message), 7):  # arrives in pieces
            results.feed(message[start : start + 7])
        self.assertTrue(results.ok)
        (dataset,) = results.datasets
        dataset.notebook, dataset.created_at = notebook, notebook.updated_at
        dataset.save()
        url = f"/datasets/{Dataset.objects.get().pk}/"
        self.assertContains(self.client.get(url + "?page=2"), "&lt;i&gt;149&lt;/i&gt;")
        self.assertContains(self.client.get(url + "?page=x"), "Page 1 of 2")
        self.assertContains(self.client.get(url), "&lt;b&gt;Who&lt;/b&gt;")
        download = b"".join(self.client.get(url + "file").streaming_content)
        self.assertEqual(download.decode("utf-8-sig"), body)

        self.client.force_login(User.objects.create(username="admin", is_staff=True))
        place = f"/flows/{notebook.pk}/"
        for private in (
            url,
            url + "file",
            place,
            place + "file",
            place + "status",
            place + "blocks/b1",
        ):
            self.assertEqual(self.client.get(private).status_code, 404, private)
        for action in ("run", "stop", "delete", "save", "rebuild"):
            self.assertEqual(self.client.post(place + action).status_code, 404)
        self.assertNotContains(self.client.get("/flows/"), "Mine")

    def test_block_results_are_checked(self):
        results = Results()
        message = {
            "type": "block",
            "id": "b1",
            "outputs": {
                "out": {"rows_total": 1, "columns": [["a", "text"]], "rows": [["x" * 500]]}
            },
        }
        results.feed(json.dumps(message).encode() + b"\n")
        self.assertEqual(len(results.outputs["b1"]["outputs"]["out"]["rows"][0][0]), 200)
        with self.assertRaises(ValueError):
            Results().feed(b'{"type": "block", "id": "../x"}\n')


class MoreBlocksTests(TestCase):
    """The fuller set of blocks (2026-12-31): each one's columns and work, on a small table."""

    def setUp(self):
        import pandas

        from .blocks import kinds_of

        self.frame = pandas.DataFrame({
            "council": ["Fife", "Angus", "fife", "Moray", "Angus", None],
            "family": ["A", "B", "A", "B", "B", "A"],
            "year": ["2021-22", "2021-22", "2022-23", "2022-23", "2022-23", "2021-22"],
            "value": [10.0, 20.0, None, 40.0, 25.0, 5.0],
            "other": [1.0, 2.0, 3.0, None, 5.0, 6.0],
            "date": ["2024-03-04", "31/12/2023", None, "45000", "2024-04-01", "2023-01-15"],
        })  # fmt: skip
        self.columns = kinds_of(self.frame)

    def work(self, kind, settings):
        from .blocks import kinds_of, plan
        from .blocks import run as run_block

        planned = plan(kind, settings, [self.columns], {"last": {}})["out"]
        result = run_block(kind, settings, [self.frame], None)["out"]
        if planned is not None:
            self.assertEqual(list(planned), list(result.columns), kind)
            found = kinds_of(result)
            for name, kind_of in planned.items():
                if result[name].notna().any():
                    self.assertEqual(found[name], kind_of, f"{kind}: {name}")
        return result

    def column(self, kind, settings, name=None):
        values = self.work(kind, settings)[name or settings["name"]]
        return [None if value is None or value != value else value for value in values]

    def test_rows(self):
        between = {"column": "value", "test": "between", "value": "10", "value2": "25"}
        self.assertEqual(len(self.work("filter", {"match": "all", "conditions": [between]})), 3)
        pattern = {"column": "council", "test": "matches", "value": "f*e"}
        self.assertEqual(len(self.work("filter", {"match": "all", "conditions": [pattern]})), 2)
        formula = {"match": "formula", "formula": "value > other * 5"}
        self.assertEqual(list(self.work("filter", formula)["council"]), ["Fife", "Angus"])
        last = self.work("slice", {"which": "last", "count": 1, "within": ["family"]})
        self.assertEqual(list(last["value"].fillna(0)), [25.0, 5.0])
        none = self.work("distinct", {"columns": ["council"], "keep": "none"})
        self.assertEqual(list(none["council"].fillna("-")), ["Fife", "fife", "Moray", "-"])
        self.assertEqual(len(self.work("drop_blank", {"columns": [], "how": "any"})), 3)
        sample = {"how": "count", "count": 2, "seed": 1, "within": []}
        self.assertEqual(list(self.work("sample", sample).index), [0, 1])
        ordered = self.work("sort", {"sorts": [{"column": "council"}], "blanks": "first"})
        self.assertEqual(list(ordered["council"].fillna("-"))[:2], ["-", "Angus"])

    def test_columns(self):
        moved = self.work("move", {"mode": "after", "columns": ["value"], "anchor": "council"})
        self.assertEqual(list(moved.columns)[:3], ["council", "value", "family"])
        numbers = self.work("select", {"mode": "keep_type", "kind": "number"})
        self.assertEqual(list(numbers.columns), ["value", "other"])
        tidy = self.work("rename", {"mode": "prefix", "text": "x_", "only": ["value"]})
        self.assertIn("x_value", tidy.columns)
        dates = self.work("convert", {"columns": ["date"], "to": "date"})["date"]
        self.assertEqual(list(dates.fillna("")), ["2024-03-04", "2023-12-31", "", "2023-03-15",
                                                 "2024-04-01", "2023-01-15"])  # fmt: skip
        filled = self.work("fill", {"columns": ["value"], "method": "median", "within": ["family"]})
        self.assertEqual(filled["value"][2], 7.5)
        between = self.work("fill", {"columns": ["value"], "method": "between"})
        self.assertEqual(between["value"][2], 30.0)
        swaps = [{"find": "", "put": "Nowhere"}, {"find": "ANGUS", "put": "Angus council"}]
        replaced = self.work("replace", {"columns": ["council"], "mode": "whole",
                                         "replacements": swaps})["council"]  # fmt: skip
        self.assertEqual(list(replaced)[1::4], ["Angus council", "Nowhere"])
        parts = self.work("date_parts", {"column": "date", "parts": ["financial_year", "weekday"]})
        self.assertEqual(parts["date_financial_year"][4], "2024-25")
        self.assertEqual(parts["date_weekday"][0], "Monday")
        taken = {"column": "year", "what": "between", "after": "-", "before": "", "name": "end"}
        self.assertEqual(self.column("extract", taken)[0], "22")
        words = self.work("split", {"column": "year", "separator": "-", "mode": "rows"})
        self.assertEqual(len(words), 12)

    def test_calculations(self):
        quick = {"a": "value", "op": "percent_of", "b_kind": "column", "b_column": "other",
                 "name": "q"}  # fmt: skip
        self.assertEqual(self.column("quick", quick)[:2], [1000.0, 1000.0])
        rules = [{"column": "value", "test": ">", "value": "20", "then": "High"},
                 {"column": "value", "test": "blank", "then_kind": "column",
                  "then_column": "council"}]  # fmt: skip
        conditional = {"rules": rules, "otherwise": "Low", "name": "level"}
        self.assertEqual(self.column("conditional", conditional), ["Low", "Low", "fife", "High",
                                                                    "High", "Low"])  # fmt: skip
        bands = [{"up_to": 10, "label": ""}, {"up_to": 25, "label": "Middle"}, {"up_to": ""}]
        edges = {"column": "value", "method": "edges", "bands": bands, "name": "band"}
        self.assertEqual(self.column("bin", edges), ["up to 10", "Middle", None, "over 25",
                                                     "Middle", "up to 10"])  # fmt: skip
        quartiles = {"column": "value", "method": "quantile", "count": 2, "labels": "range",
                     "name": "half"}  # fmt: skip
        self.assertEqual(self.column("bin", quartiles)[3], "25 to 40")
        running = {"how": "sum", "column": "value", "order": "year", "within": ["family"],
                   "name": "run"}  # fmt: skip
        self.assertEqual(self.column("cumulative", running), [10.0, 20.0, None, 60.0, 85.0, 15.0])
        moving = {"how": "mean", "column": "value", "size": 2, "complete": True, "name": "ma"}
        self.assertEqual(self.column("rolling", moving)[1], 15.0)
        shifted = {"column": "council", "steps": 1, "direction": "next", "within": ["family"],
                   "name": "next"}  # fmt: skip
        self.assertEqual(self.column("shift", shifted)[0], "fife")
        numbered = {"order": "value", "descending": True, "within": ["family"], "start": 1,
                    "name": "n"}  # fmt: skip
        self.assertEqual(self.column("row_number", numbered), [1.0, 3.0, 3.0, 1.0, 2.0, 2.0])
        across = {"how": "which_max", "columns": ["value", "other"], "name": "top"}
        self.assertEqual(self.column("row_figure", across)[2], "other")
        index = {"column": "value", "how": "index", "base_column": "year",
                 "base_value": "2021-22", "within": ["family"], "name": "i"}  # fmt: skip
        self.assertEqual(self.column("scale", index), [100.0, 100.0, None, 200.0, 125.0, 50.0])
        ranked = {"column": "value", "best": "highest", "method": "dense", "within": [],
                  "name": "r"}  # fmt: skip
        self.assertEqual(self.column("rank", ranked), [4.0, 3.0, None, 1.0, 2.0, 5.0])

    def test_summaries(self):
        counted = self.work("count_values", {"columns": ["family"], "share": True, "name": "n"})
        self.assertEqual(list(counted["share"]), [0.5, 0.5])
        hows = ("std", "q1", "q3", "filled", "mode", "join")
        group = {"by": ["family"], "measures": [
            {"how": how, "column": "council" if how in ("mode", "join") else "value", "name": how}
            for how in hows]}  # fmt: skip
        summary = self.work("group", group)
        self.assertEqual(summary["join"][0], "Fife, fife")
        self.assertEqual(summary["q3"][1], 32.5)
        pivot = {"rows": ["family"], "names": "year", "values": "value", "how": "median",
                 "fill": "0"}  # fmt: skip
        from .blocks import run as run_block

        wide = run_block("pivot", pivot, [self.frame], None)["out"]
        self.assertEqual(list(wide["2022-23"]), [0.0, 32.5])
        described = self.work("profile", {"columns": ["value"]})
        self.assertEqual((described["blanks"][0], described["median"][0]), (1.0, 20.0))
        pairs = self.work("correlate", {"columns": ["value", "other"], "method": "pearson"})
        self.assertEqual(pairs["rows"][0], 4.0)
        turned = run_block("transpose", {"header": "", "name": "column"}, [self.frame], None)["out"]
        self.assertEqual(list(turned["column"])[:2], ["council", "family"])

    def test_joins(self):
        import pandas

        from .blocks import run as run_block

        left = pandas.DataFrame({"k": ["a", "b", "c"], "x": [1.0, 2.0, 3.0]})
        right = pandas.DataFrame({"k": ["a", "a", "d"], "y": [4.0, 5.0, 6.0]})
        pairs = [{"left": "k", "right": "k"}]

        def join(how):
            return run_block("join", {"how": how, "pairs": pairs}, [left, right], None)["out"]

        self.assertEqual(list(join("anti")["k"]), ["b", "c"])
        self.assertEqual(list(join("semi")["k"]), ["a"])
        self.assertEqual(list(join("right")["k"]), ["a", "a", "d"])
        self.assertEqual(len(join("cross")), 9)
        both = run_block("append", {"columns": "common", "source": "from"}, [left, right], None)
        self.assertEqual(list(both["out"].columns), ["k", "from"])

    def test_new_formula_functions(self):
        import pandas

        frame = pandas.DataFrame({"d": ["2024-03-04"], "t": ["about 12.5%"], "n": [-2.0]})
        found = {
            source: evaluate(parse(source), frame)[0]
            for source in ('financial_year(d)', 'format_date(d, "D MMMM YYYY")',
                           'add_months(d, 1)', 'first_number(t)', 'title("south east")',
                           'coalesce(blank, n)', 'divide(1, 0, 7)', 'matches(t, "*12?5*")',
                           'split_part("a-b-c", "-", -1)', 'pad("7", 3, "0")')
        }  # fmt: skip
        wanted = ["2023-24", "4 March 2024", "2024-04-04", 12.5, "South East", -2.0, 7.0, True,
                  "c", "007"]  # fmt: skip
        self.assertEqual(list(found.values()), wanted)

    def test_old_blocks_still_read(self):
        # Convert and Fill took one column before; such flows still work.
        old = {"id": "b1", "kind": "convert", "settings": {"column": "x", "to": "text"}}
        flow = clean({"blocks": [old], "lines": []})
        self.assertEqual(flow["blocks"][0]["settings"]["columns"], ["x"])
        converted = self.work("fill", {"column": "value", "method": "value", "value": "0"})
        self.assertEqual(converted["value"][2], 0.0)
