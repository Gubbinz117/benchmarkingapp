"""Run queued notebooks, and rerun them when their owner's silver layer changes."""

import gzip
import io
import json
import logging
import os
import select
import subprocess
import sys
import tempfile
import time
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from silver import layer
from silver.enrich import is_current, layer_key
from silver.models import Enrichment, Expenditure

from .models import Dataset, Notebook, Run

logger = logging.getLogger(__name__)

KERNEL = Path(__file__).with_name("kernel.py")
TIME_LIMIT = 120  # seconds
MAX_HEADER, MAX_DATA = 4_000_000, 100_000_000  # bytes
RUNS_KEPT = 5
SETTLE = timedelta(minutes=2)
INTERNAL = {"id", "owner", "source_row"}  # columns that mean nothing to a notebook


class RunError(Exception):
    """Shown to the notebook's owner."""


def table_columns(model) -> list[str]:
    """The columns a notebook sees, starting with what identifies a row."""
    added = {
        field.name
        for base in model.__mro__[1:]
        if hasattr(base, "_meta")
        for field in base._meta.local_fields
    }
    names = [f.name for f in model._meta.fields if f.name not in INTERNAL]
    return sorted(names, key=lambda name: name in added)


def write_extract(owner, path: Path) -> None:
    """Copy the owner's silver layer, and nothing else, to a separate database."""
    tables = {
        "indicator_values": layer.values(owner).order_by(
            "code", "price_basis", "local_authority", "year"
        ),
        "indicators": layer.indicators(owner),
        "averages": layer.averages(owner).order_by("code", "price_basis", "year", "group"),
        "expenditure": Expenditure.objects.order_by("local_authority", "year", "id"),
    }
    with connection.cursor() as cursor:
        cursor.execute("ATTACH DATABASE %s AS extract", [str(path)])
        try:
            for name, rows in tables.items():
                fields = table_columns(rows.model)
                sql, params = rows.values_list(*fields).query.sql_with_params()
                columns = ", ".join(f'"{field}"' for field in fields)
                cursor.execute(
                    f"CREATE TABLE extract.{name} AS WITH source({columns}) AS ({sql}) "
                    "SELECT * FROM source",
                    params,
                )
        finally:
            cursor.execute("DETACH DATABASE extract")


class Results:
    """Reads what the kernel sends. It ran someone's code, so check everything."""

    def __init__(self):
        self.buffer = bytearray()
        self.outputs, self.datasets = {}, []
        self.ended, self.ok, self.reason = False, False, ""
        self.left, self.received, self.body = 0, 0, None

    def feed(self, data: bytes) -> None:
        self.buffer += data
        while self.buffer:
            if self.body is not None:
                part = bytes(self.buffer[: self.left])
                del self.buffer[: len(part)]
                self.body[1].write(part)
                self.left -= len(part)
                if self.left:
                    return
                self.finish_dataset()
                continue
            end = self.buffer.find(b"\n")
            if end < 0:
                if len(self.buffer) > MAX_HEADER:
                    raise RunError("A cell showed too much at once.")
                return
            line = bytes(self.buffer[:end])
            del self.buffer[: end + 1]
            self.read_header(json.loads(line))

    def read_header(self, header: dict) -> None:
        match header["type"]:
            case "refused":
                logger.error("Notebook sandbox unavailable: %s", header["reason"])
                raise RunError("Notebooks can't run safely on this server, so they're turned off.")
            case "cell":
                shown = {
                    name: header[name]
                    for name in ("value", "table", "error", "text")
                    if header.get(name)
                }
                self.outputs[str(int(header["index"]))] = shown
            case "dataset":
                self.left = int(header["bytes"])
                self.received += self.left
                if self.left < 1 or self.received > MAX_DATA:
                    raise RunError("The saved datasets are too big. Save fewer rows or columns.")
                columns = [
                    {"name": str(column["name"]), "number": bool(column["number"])}
                    for column in header["columns"]
                ]
                dataset = Dataset(
                    name=str(header["name"])[:80], columns=columns, row_count=int(header["rows"])
                )
                packed = io.BytesIO()
                self.body = (packed, gzip.GzipFile(fileobj=packed, mode="wb", mtime=0), dataset)
            case "end":
                self.ended, self.ok = True, bool(header["ok"])
                self.reason = str(header.get("reason", ""))

    def finish_dataset(self) -> None:
        packed, file, dataset = self.body
        file.close()
        dataset.content = packed.getvalue()
        self.datasets.append(dataset)
        self.body = None


def run_kernel(folder: str, results: Results, stopped) -> None:
    """Run the notebook in its own process. Raise RunError if it doesn't finish."""
    environment = {
        "PATH": os.defpath,
        "HOME": folder,
        "LANG": "C.UTF-8",
        "TZ": settings.TIME_ZONE,
        "OPENBLAS_NUM_THREADS": "1",
    }
    command = [sys.executable, "-I", "-B", str(KERNEL), folder]
    command += [str(settings.NOTEBOOK_MEMORY_MB), str(TIME_LIMIT)]
    with open(f"{folder}/stderr", "w+b") as errors:
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=errors,
            env=environment,
            cwd=folder,
        )
        deadline = time.monotonic() + TIME_LIMIT
        try:
            while True:
                ready, _, _ = select.select([process.stdout], [], [], 1)
                if ready:
                    data = os.read(process.stdout.fileno(), 1 << 20)
                    if not data:
                        break
                    results.feed(data)
                if time.monotonic() > deadline:
                    raise RunError(f"Stopped after {TIME_LIMIT} seconds, the limit for a run.")
                if stopped():
                    raise RunError("Stopped.")
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise RunError("The notebook interfered with how its results are sent.") from error
        finally:
            process.kill()
            process.wait()
            process.stdout.close()
        if not results.ended:
            errors.seek(0)
            logger.warning("Notebook ended early: %s", errors.read(2000).decode(errors="replace"))
            raise RunError("The notebook ended early. It probably ran out of memory or time.")


def execute(run: Run) -> None:
    """Run one notebook. Its datasets are replaced only if every cell works."""
    owner = run.notebook.owner
    results = Results()
    run.state, run.started_at = Run.State.RUNNING, timezone.now()
    run.silver_key = layer_key(owner)
    run.save()

    def stopped() -> bool:
        return not Run.objects.filter(pk=run.pk, state=Run.State.RUNNING).exists()

    try:
        with tempfile.TemporaryDirectory(prefix="notebook-") as folder:
            write_extract(owner, Path(folder, "silver.sqlite3"))
            Path(folder, "cells.json").write_text(json.dumps(run.cells), encoding="utf-8")
            run_kernel(folder, results, stopped)
        state, error = Run.State.DONE if results.ok else Run.State.FAILED, results.reason
    except RunError as problem:
        state, error = Run.State.FAILED, str(problem)
    with transaction.atomic():
        if stopped():  # or the notebook was deleted
            state, error = Run.State.STOPPED, ""
        now = timezone.now()
        if not Run.objects.filter(pk=run.pk).update(
            state=state, error=error, outputs=results.outputs, finished_at=now
        ):
            return
        if state == Run.State.DONE:
            run.notebook.datasets.all().delete()
            # If a name somehow came twice, the last one wins.
            for dataset in {item.name: item for item in results.datasets}.values():
                dataset.notebook, dataset.created_at = run.notebook, now
                dataset.save()
        kept = Run.objects.filter(notebook=run.notebook).values_list("pk", flat=True)[:RUNS_KEPT]
        Run.objects.filter(notebook=run.notebook).exclude(pk__in=list(kept)).delete()
    logger.info("Notebook %s: %s", run.notebook_id, state)


def queue(notebook: Notebook, automatic: bool = False) -> Run:
    """Ask for a run, in place of any run that's still waiting."""
    with transaction.atomic():
        notebook.runs.filter(state=Run.State.QUEUED).delete()
        return notebook.runs.create(cells=notebook.cells, automatic=automatic)


def queue_stale() -> int:
    """Queue notebooks whose datasets were made from an older silver layer."""
    if not is_current():
        return 0  # silver is about to be recalculated
    # Cells save one by one, so wait for a pause rather than run after each of them.
    if Enrichment.objects.first().built_at > timezone.now() - SETTLE:
        return 0
    count = 0
    notebooks = Notebook.objects.filter(keep_updated=True, owner__is_active=True)
    for notebook in notebooks.select_related("owner"):
        last = notebook.runs.first()
        # Only after the owner has run it themselves, and once for each change.
        if last is None or last.active or last.silver_key == layer_key(notebook.owner):
            continue
        queue(notebook, automatic=True)
        count += 1
    return count


def recover() -> None:
    """After a restart, close runs that were cut off."""
    Run.objects.filter(state=Run.State.RUNNING).update(
        state=Run.State.FAILED,
        error="The app restarted during this run. Run it again.",
        finished_at=timezone.now(),
    )


def run_next() -> bool:
    run = Run.objects.filter(state=Run.State.QUEUED).select_related("notebook__owner").last()
    if run is None:
        return False
    execute(run)
    return True
