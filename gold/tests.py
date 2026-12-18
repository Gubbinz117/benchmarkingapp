import json
import os
from io import BytesIO
from unittest.mock import patch

from django.conf import settings
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from accounts.models import User
from accounts.testing import SignedIn
from silver import enrich as enrich_module
from silver.enrich import enrich_stale, save_edits
from silver.models import Enrichment, IndicatorInfo, IndicatorValue

from . import runner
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


class RunTests(SignedIn, TransactionTestCase):
    """Real runs. Not in a transaction, because the silver copy is a separate database."""

    def setUp(self):
        super().setUp()
        add_silver()
        self.other = User.objects.create(username="other")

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

    def test_runs_again_when_the_owners_layer_changes(self):
        notebook = self.run_cells('save(load("indicators")[["aim"]], "Aim")').notebook
        Notebook.objects.create(owner=self.user, name="Never run")
        self.assertEqual(queue_stale(), 0)
        save_edits(self.other, {"X1": {"aim": "none"}})
        self.assertEqual(queue_stale(), 0)
        save_edits(self.user, {"X1": {"aim": "higher"}})
        self.assertEqual(queue_stale(), 0)  # more edits may follow
        self.settle()
        self.assertEqual((queue_stale(), queue_stale()), (1, 0))
        with patch.object(runner, "logger"):
            self.assertTrue(run_next())
            self.assertFalse(run_next())
        self.assertTrue(notebook.runs.first().automatic)
        self.assertEqual(list(notebook.datasets.get().rows()), [["higher"]])
        self.assertEqual(queue_stale(), 0)

    def test_stopping_and_restarting(self):
        notebook = Notebook.objects.create(
            owner=self.user, name="Slow", cells=[{"kind": "code", "source": "while True: pass"}]
        )
        run = queue(notebook)
        real = runner.subprocess.Popen

        def start_then_stop(*args, **options):
            process = real(*args, **options)
            self.client.post(f"/notebooks/{notebook.pk}/stop")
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


class PageTests(SignedIn, TestCase):
    def create(self, **data):
        self.client.post("/notebooks/", data)
        return Notebook.objects.latest("pk")

    def test_create_edit_and_queue(self):
        notebook = self.create(name="Mine")
        url = f"/notebooks/{notebook.pk}/"
        self.assertContains(self.client.get(url), "Latest results")
        data = {"name": "Renamed", "kind": ["code", "text"], "source": ["1 +\r\n1", "<b>x</b>"]}
        self.assertRedirects(self.client.post(url, {**data, "run": "1"}), url)
        notebook.refresh_from_db()
        self.assertEqual((notebook.name, notebook.keep_updated), ("Renamed", False))
        self.assertEqual(notebook.cells[0]["source"], "1 +\n1")
        self.assertTrue(self.client.get(url + "status").json()["active"])
        notebook.runs.update(
            state="failed", outputs={"0": {"error": "<script>"}, "1": {"text": "old"}}
        )
        page = self.client.get(url)
        self.assertContains(page, "&lt;script&gt;")
        self.assertNotContains(page, "<b>x</b>")
        bad = self.client.post(url, {"kind": ["code"], "source": []})
        self.assertEqual(bad.status_code, 400)
        self.client.post(url + "delete")
        self.assertFalse(Notebook.objects.exists())

    def test_ipynb_round_trip(self):
        cells = [{"kind": "text", "source": "# Hi\nthere"}, {"kind": "code", "source": "a = 'é'"}]
        self.assertEqual(from_ipynb(to_ipynb(cells).encode()), cells)
        file = BytesIO(to_ipynb(cells).encode())
        file.name = "My work.ipynb"
        notebook = self.create(file=file)
        self.assertEqual((notebook.name, notebook.cells), ("My work", cells))
        response = self.client.get(f"/notebooks/{notebook.pk}/file")
        self.assertEqual(len(json.loads(response.content)["cells"]), 2)
        for content in (b"nope", b"[]", b'{"cells": [1]}', b"\xff"):
            file = BytesIO(content)
            file.name = "bad.ipynb"
            self.assertEqual(self.client.post("/notebooks/", {"file": file}).status_code, 400)

    def test_datasets_show_download_and_stay_private(self):
        notebook = self.create(name="Mine")
        results = Results()
        body = "name,n\n" + "".join(f"<i>{n}</i>,{n}\n" for n in range(150))
        header = {
            "type": "dataset",
            "name": "Numbers £",
            "columns": [{"name": "name", "number": False}, {"name": "n", "number": True}],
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
        download = b"".join(self.client.get(url + "file").streaming_content)
        self.assertEqual(download.decode("utf-8-sig"), body)

        self.client.force_login(User.objects.create(username="admin", is_staff=True))
        place = f"/notebooks/{notebook.pk}/"
        for private in (url, url + "file", place, place + "file", place + "status"):
            self.assertEqual(self.client.get(private).status_code, 404, private)
        for action in ("", "stop", "delete"):
            self.assertEqual(self.client.post(place + action).status_code, 404)
        self.assertNotContains(self.client.get("/notebooks/"), "Mine")
