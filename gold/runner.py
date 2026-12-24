"""Run queued flows, and rerun them when their owner's silver layer changes.

Notebooks (people's own Python) no longer run: they gave way to flows of building blocks.
Their kernel is kept only so the sandbox tests can try to escape it (NOTEBOOKS_RUN).
"""

import gzip
import hashlib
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
from silver.models import (
    Build,
    CouncilSpending,
    Enrichment,
    Expenditure,
    Indicator,
    IndicatorAverage,
    IndicatorValue,
)
from silver.periods import shown
from silver.spending import current_pack
from silver.spending import key as spending_key

from . import sources
from .blocks import source_name
from .models import Dataset, Notebook, Run

logger = logging.getLogger(__name__)

KERNEL = Path(__file__).with_name("kernel.py")
FLOW_KERNEL = Path(__file__).with_name("flow_kernel.py")
NOTEBOOKS_RUN = False  # only the sandbox tests turn this on
MAX_BLOCK_INFO = 2_000_000  # bytes of samples a run keeps
TIME_LIMIT = 120  # seconds
MAX_HEADER, MAX_DATA = 4_000_000, 100_000_000  # bytes
RUNS_KEPT = 5
SETTLE = timedelta(minutes=2)
INTERNAL = {"id", "owner", "source_row"}
FLOW_TABLES = {
    "indicator_values": IndicatorValue,
    "indicators": Indicator,
    "averages": IndicatorAverage,
    "expenditure": Expenditure,
    "council_spending": CouncilSpending,
}  # columns that mean nothing to a notebook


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


def reads_spending(flow: dict | None) -> bool:
    return any(
        block["kind"] == "read" and block["settings"].get("table") == "council_spending"
        for block in (flow or {}).get("blocks", [])
    )


def inputs_key(owner, flow: dict | None) -> str:
    """Changes whenever the clean data this flow reads does."""
    found = layer_key(owner)
    found = f"{found[:40]} {spending_key()}" if reads_spending(flow) else found
    if keys := sources.read_by(flow):
        found = f"{found} {hashlib.sha256(sources.stamp(keys).encode()).hexdigest()[:16]}"
    return found


SHOWN = ("indicator_values", "averages")  # with the period in words, beside the LGBF's year


def write_extract(owner, path: Path, spending: bool = False, read: tuple = ()) -> None:
    """Copy the owner's silver layer, and nothing else, to a separate database.

    Council spending is by far the biggest table, so it's only copied for a flow that reads it.
    """
    tables = {
        "indicator_values": layer.values(owner).order_by(
            "code", "price_basis", "local_authority", "year"
        ),
        "indicators": layer.indicators(owner),
        "averages": layer.averages(owner).order_by("code", "price_basis", "year", "group"),
        "expenditure": Expenditure.objects.order_by("local_authority", "year", "id"),
    }
    if spending:
        tables["council_spending"] = CouncilSpending.objects.order_by("id")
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
                if name in SHOWN:
                    add_period_shown(cursor, name)
            for key in read:
                sources.write(cursor, key)
        finally:
            cursor.execute("DETACH DATABASE extract")


def add_period_shown(cursor, name: str) -> None:
    """`period_shown`: the period each figure really covers, in words (silver/periods.py)."""
    cursor.execute(f"ALTER TABLE extract.{name} ADD COLUMN period_shown TEXT")
    cursor.execute(f"SELECT DISTINCT period, period_kind, year FROM extract.{name}")
    for period, kind, year in cursor.fetchall():
        cursor.execute(
            f"UPDATE extract.{name} SET period_shown = %s "
            "WHERE period IS %s AND period_kind IS %s AND year IS %s",
            [shown(period, kind) if period else year, period, kind, year],
        )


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
            case "block":
                self.outputs[block_key(header["id"])] = block_summary(header)
            case "dataset":
                self.left = int(header["bytes"])
                self.received += self.left
                if self.left < 1 or self.received > MAX_DATA:
                    raise RunError("The saved datasets are too big. Save fewer rows or columns.")
                columns = [
                    {
                        "name": str(column["name"]),
                        "number": bool(column["number"]),
                        **(
                            {"description": str(column["description"])[:500]}
                            if column.get("description")
                            else {}
                        ),
                    }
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


def block_key(value) -> str:
    value = str(value)
    if not value.startswith("b") or not value[1:].isdecimal() or len(value) > 7:
        raise ValueError("bad block id")
    return value


def block_table(table) -> dict:
    """A block's result as sent by the flow process, checked and trimmed."""
    columns = [[str(name)[:200], str(kind)[:10]] for name, kind in table["columns"][:500]]

    def cell(item):
        if item is None or isinstance(item, (bool, int, float)):
            return item
        return str(item)[:200]

    rows = [[cell(item) for item in row[:80]] for row in table["rows"][:100]]
    return {"rows_total": int(table["rows_total"]), "columns": columns, "rows": rows}


def block_summary(header: dict) -> dict:
    summary = {}
    if header.get("error"):
        summary["error"] = str(header["error"])[:1000]
    if header.get("warning"):
        summary["warning"] = str(header["warning"])[:1000]
    if "outputs" in header:
        summary["outputs"] = {
            str(port)[:40]: block_table(table)
            for port, table in list(header["outputs"].items())[:8]
        }
    elif "rows_total" in header:
        summary["outputs"] = {"in": block_table(header)}
    return summary


def run_kernel(folder: str, results: Results, stopped, kernel: Path | None = None) -> None:
    """Run the notebook in its own process. Raise RunError if it doesn't finish."""
    environment = {
        "PATH": os.defpath,
        "HOME": folder,
        "LANG": "C.UTF-8",
        "TZ": settings.TIME_ZONE,
        "OPENBLAS_NUM_THREADS": "1",
    }
    command = [sys.executable, "-I", "-B", str(kernel or KERNEL), folder]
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
            raise RunError("The run interfered with how its results are sent.") from error
        finally:
            process.kill()
            process.wait()
            process.stdout.close()
        if not results.ended:
            errors.seek(0)
            logger.warning("Run ended early: %s", errors.read(2000).decode(errors="replace"))
            raise RunError("The run ended early. It probably ran out of memory or time.")


def column_kind(field) -> str:
    kind = field.get_internal_type()
    if kind == "BooleanField":
        return "flag"
    if kind in ("FloatField", "DecimalField") or kind.endswith("IntegerField"):
        return "number"
    return "text"


def table_kinds(model) -> dict:
    fields = {field.name: field for field in model._meta.fields}
    found = {name: column_kind(fields[name]) for name in table_columns(model)}
    if model in (IndicatorValue, IndicatorAverage):
        found["period_shown"] = "text"
    return found


def dataset_name(dataset: Dataset) -> str:
    return f"{dataset.notebook.name} / {dataset.name}"


def readable_datasets(owner, notebook=None):
    """The owner's datasets a flow can read: never its own, which it is about to replace."""
    found = Dataset.objects.filter(notebook__owner=owner).select_related("notebook")
    if notebook is not None:
        found = found.exclude(notebook=notebook)
    return found.defer("content")


def known_for(owner, notebook=None) -> dict:
    """What a flow's blocks can read, for checking it before it runs."""
    datasets = {
        dataset_name(dataset): {
            column["name"]: "number" if column["number"] else "text" for column in dataset.columns
        }
        for dataset in readable_datasets(owner, notebook)
    }
    last = {}
    run = notebook.runs.filter(flow__isnull=False).first() if notebook and notebook.pk else None
    for block_id, summary in (run.outputs if run else {}).items():
        last[block_id] = {
            port: {name: kind for name, kind in table["columns"]}
            for port, table in summary.get("outputs", {}).items()
        }
    return {
        "tables": {name: table_kinds(model) for name, model in FLOW_TABLES.items()},
        "datasets": datasets,
        "councils": councils(),
        "areas": spending_areas(),
        "sources": sources.catalogue(),
        "last": last,
    }


def spending_areas() -> list[str]:
    pack = current_pack()
    return [item["title"] for item in pack["returns"].values()] if pack else []


def councils() -> list[str]:
    from silver.models import IndicatorValue

    return sorted(
        IndicatorValue.objects.filter(owner=None)
        .values_list("local_authority", flat=True)
        .distinct()
    )


def write_flow_job(run: Run, folder: str) -> None:
    from reports import starter

    owner, flow = run.notebook.owner, run.flow
    known = known_for(owner, run.notebook)
    known.pop("last")
    for key in sources.read_by(flow):  # what the kernel may read, as it was copied
        if key in known["sources"]:
            known["tables"][source_name(key)] = known["sources"][key]["columns"]
    wanted = {
        block["settings"].get("dataset")
        for block in flow["blocks"]
        if block["kind"] == "read" and block["settings"].get("table") == "dataset"
    }
    files = {}
    for number, dataset in enumerate(readable_datasets(owner, run.notebook).defer(None)):
        name = dataset_name(dataset)
        if name not in wanted:
            continue
        file = f"dataset-{number}.csv"
        with open(Path(folder, file), "wb") as out:
            out.write(gzip.decompress(dataset.content))
        files[name] = {"file": file}
    job = {
        "flow": flow,
        "upto": run.upto,
        "known": known,
        "datasets": files,
        "programs": {
            "layout": starter.LAYOUT.replace("{notes}", "{}"),
            "data": starter.DATA,
            "families": starter.FAMILIES,
        },
    }
    Path(folder, "flow.json").write_text(json.dumps(job), encoding="utf-8")


def execute(run: Run) -> None:
    """Run one flow. Its datasets are replaced only if every block works."""
    owner = run.notebook.owner
    results = Results()
    run.state, run.started_at = Run.State.RUNNING, timezone.now()
    run.silver_key = inputs_key(owner, run.flow)
    run.save()

    def stopped() -> bool:
        return not Run.objects.filter(pk=run.pk, state=Run.State.RUNNING).exists()

    try:
        if run.flow is None and not NOTEBOOKS_RUN:
            raise RunError("Notebooks no longer run. Rebuild this one as a flow.")
        with tempfile.TemporaryDirectory(prefix="flow-") as folder:
            write_extract(owner, Path(folder, "silver.sqlite3"), reads_spending(run.flow),
                          tuple(sources.read_by(run.flow)))  # fmt: skip
            if run.flow is None:
                Path(folder, "cells.json").write_text(json.dumps(run.cells), encoding="utf-8")
                run_kernel(folder, results, stopped)
            else:
                write_flow_job(run, folder)
                run_kernel(folder, results, stopped, FLOW_KERNEL)
        state, error = Run.State.DONE if results.ok else Run.State.FAILED, results.reason
    except RunError as problem:
        state, error = Run.State.FAILED, str(problem)
    if state == Run.State.FAILED:
        # The flow's own block errors are its owner's to fix; this says where to look.
        logger.warning("Run %s of flow %s failed: %s", run.pk, run.notebook_id,
                       (error or "a block failed, see the flow")[:500])  # fmt: skip
    outputs = results.outputs
    if len(json.dumps(outputs)) > MAX_BLOCK_INFO:
        outputs = {key: {**value, "outputs": {}} for key, value in outputs.items()}
    with transaction.atomic():
        if stopped():  # or the flow was deleted
            state, error = Run.State.STOPPED, ""
        now = timezone.now()
        if not Run.objects.filter(pk=run.pk).update(
            state=state, error=error, outputs=outputs, finished_at=now
        ):
            return
        if state == Run.State.DONE and not run.upto:
            run.notebook.datasets.all().delete()
            # If a name somehow came twice, the last one wins.
            for dataset in {item.name: item for item in results.datasets}.values():
                dataset.notebook, dataset.created_at = run.notebook, now
                dataset.save()
        kept = Run.objects.filter(notebook=run.notebook).values_list("pk", flat=True)[:RUNS_KEPT]
        Run.objects.filter(notebook=run.notebook).exclude(pk__in=list(kept)).delete()
    logger.info("Flow %s: %s", run.notebook_id, state)


def queue(notebook: Notebook, automatic: bool = False, upto: str = "") -> Run:
    """Ask for a run, in place of any run that's still waiting.

    With `upto`, only the blocks that block needs run, to show its result; nothing is saved.
    """
    with transaction.atomic():
        notebook.runs.filter(state=Run.State.QUEUED).delete()
        return notebook.runs.create(
            cells=notebook.cells, flow=notebook.flow, automatic=automatic, upto=upto
        )


def queue_stale() -> int:
    """Queue notebooks whose datasets were made from an older silver layer."""
    if not is_current():
        return 0  # silver is about to be recalculated
    # Cells save one by one, so wait for a pause rather than run after each of them.
    if Enrichment.objects.first().built_at > timezone.now() - SETTLE:
        return 0
    # Workbooks load one by one too.
    loaded = Build.objects.filter(source__startswith="lfr_").first()
    loading = loaded is not None and loaded.built_at > timezone.now() - SETTLE
    count = 0
    notebooks = Notebook.objects.filter(
        keep_updated=True, owner__is_active=True, flow__isnull=False
    )
    for notebook in notebooks.select_related("owner"):
        last = notebook.runs.filter(upto="").first()
        # Only after the owner has run it themselves, and once for each change.
        if (
            last is None
            or last.active
            or last.silver_key == inputs_key(notebook.owner, notebook.flow)
        ):
            continue
        if loading and reads_spending(notebook.flow):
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
