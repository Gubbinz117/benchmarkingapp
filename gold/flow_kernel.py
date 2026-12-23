"""Run one flow. Started by runner.py as a separate, locked-down process.

Usage: python -I flow_kernel.py <folder with silver.sqlite3 and flow.json> <memory MB> <CPU seconds>

No one's own code runs here: only the blocks in blocks.py. The sandbox stays as a second wall.
Results go to standard output as in kernel.py: one JSON header per line, a dataset's header
followed by its CSV. Nothing here is trusted by runner.py.
"""

import contextlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from sandbox import SandboxError, lock_down  # noqa: E402

MAX_ROWS, MAX_COLUMNS = 250_000, 200
DATASET_NAME = re.compile(r"[\w][\w .()&-]{0,79}")
PORTS = {
    "Latest": "Latest",
    "Trends": "Trends",
    "Family comparison": "Family comparison",
    "Family groups": "Family groups",
}


class Context:
    """What blocks can reach: the owner's silver layer and datasets, nothing else."""

    def __init__(self, folder: str, job: dict):
        self.folder, self.job = folder, job
        self.known = job["known"]
        self.block, self.warnings = "", []

    def read_table(self, name: str, equal: dict, raw: bool = False):
        """A silver table. `raw` reads it as notebooks did, for the ready-made report's code."""
        import sqlite3

        import pandas

        if name not in self.known["tables"]:
            raise ValueError(f"There is no table {name!r}.")
        kinds = self.known["tables"][name]
        if unknown := equal.keys() - set(kinds):
            raise ValueError(f"{name} has no column {', '.join(sorted(unknown))}.")
        address = f"file:{self.folder}/silver.sqlite3?mode=ro&immutable=1"
        with contextlib.closing(sqlite3.connect(address, uri=True)) as database:
            where = " AND ".join(f'"{column}" IS ?' for column in equal) or "1"
            frame = pandas.read_sql_query(
                f"SELECT * FROM {name} WHERE {where}", database, params=list(equal.values())
            )
        if raw:
            # The ready-made report works out its own periods, as it did before this column.
            frame = frame.drop(columns=["period_shown"], errors="ignore")
            for column in {"is_latest", "own_figures"} & set(frame.columns):
                frame[column] = frame[column].astype(bool)
            return frame
        for column, kind in kinds.items():
            if kind == "flag" and column in frame.columns:
                frame[column] = frame[column].astype(bool)
            elif kind == "number" and column in frame.columns:
                frame[column] = pandas.to_numeric(frame[column], errors="coerce").astype("float64")
            elif column in frame.columns:
                frame[column] = frame[column].astype("object").where(frame[column].notna(), None)
        return frame

    def read_dataset(self, name: str):
        import pandas

        found = self.job["datasets"].get(name)
        if not found:
            raise ValueError("That dataset isn't available.")
        frame = pandas.read_csv(
            os.path.join(self.folder, found["file"]),
            dtype=str,
            keep_default_na=False,
            na_filter=False,
        )
        for column, kind in self.known["datasets"][name].items():
            if kind == "number":
                frame[column] = pandas.to_numeric(
                    frame[column].where(frame[column] != ""), errors="coerce"
                ).astype("float64")
            else:
                frame[column] = frame[column].astype("object").where(frame[column] != "", None)
        return frame

    def warn(self, text: str):
        self.warnings.append(text)

    def take_warnings(self) -> dict:
        found, self.warnings = self.warnings, []
        return {"warning": " ".join(found)} if found else {}

    def report_data(self, settings: dict) -> dict:
        """The ready-made report's figures, worked out by the app's own code (not anyone's)."""
        program = self.job["programs"]
        saved = {}

        def load(name, **equal):
            return self.read_table(name, equal, raw=True)

        def save(data, name="result"):
            saved[name] = data.reset_index(drop=True) if hasattr(data, "reset_index") else data

        basis = settings["basis"]
        scope = {
            "__name__": "__main__",
            "load": load,
            "save": save,
            "COUNCIL": settings["council"],
            "BASIS": basis,
            "YEARS": int(settings["years"]),
        }
        scope["values"] = load(
            "indicator_values", price_basis=basis, local_authority=settings["council"]
        )
        scope["indicators"] = load("indicators")
        scope["averages"] = load("averages", price_basis=basis)
        exec(compile(program["layout"], "<ready-made layout>", "exec"), scope)  # noqa: S102
        scope["NOTES"] = {
            line["theme"].strip(): line["note"].strip() for line in settings.get("notes") or []
        }
        exec(compile(program["data"], "<ready-made data>", "exec"), scope)  # noqa: S102
        exec(compile(program["families"], "<ready-made families>", "exec"), scope)  # noqa: S102
        return {port: saved[name] for port, name in PORTS.items()}


def send(out, header: dict, body: bytes = b""):
    out.write(json.dumps(header, default=str).encode() + b"\n" + body)
    out.flush()


def send_dataset(out, name: str, data, descriptions: dict):
    import pandas

    if not DATASET_NAME.fullmatch(name):
        raise ValueError("Use letters, numbers, spaces and - _ . ( ) & in a dataset's name.")
    data = data.reset_index(drop=True)
    data.columns = [str(column) for column in data.columns]
    if len(set(data.columns)) < len(data.columns):
        raise ValueError(f"{name}: two columns have the same name.")
    if not len(data.columns) or len(data.columns) > MAX_COLUMNS or len(data) > MAX_ROWS:
        raise ValueError(
            f"{name}: a dataset can have 1 to {MAX_COLUMNS} columns and up to {MAX_ROWS:,} rows. "
            f"This has {len(data.columns)} and {len(data):,}."
        )
    is_number = pandas.api.types.is_numeric_dtype
    is_bool = pandas.api.types.is_bool_dtype
    columns = [
        {
            "name": label,
            "number": bool(is_number(kind) and not is_bool(kind)),
            "description": str(descriptions.get(label, ""))[:500],
        }
        for label, kind in data.dtypes.items()
    ]
    body = data.to_csv(index=False, lineterminator="\n").encode()
    header = {"type": "dataset", "name": name, "columns": columns, "rows": len(data)}
    send(out, {**header, "bytes": len(body)}, body)


def main():
    folder, memory, seconds = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    out = os.fdopen(os.dup(1), "wb")
    nothing = os.open(os.devnull, os.O_WRONLY)
    os.dup2(nothing, 1)
    with contextlib.suppress(OSError), open("/proc/self/oom_score_adj", "w") as file:
        file.write("1000")
    os.nice(10)
    import sysconfig

    places = ("stdlib", "platstdlib", "purelib", "platlib")
    libraries = {sysconfig.get_path(name) for name in places}
    system = ("/usr/lib", "/lib", "/lib64", "/usr/share/zoneinfo", "/etc/localtime")
    devices = ("/dev/null", "/dev/urandom", "/etc/ld.so.cache")
    from flow import FlowError, run  # before locking down, so the app's folder stays closed

    try:
        lock_down([*libraries, *system, *devices, folder], memory, seconds)
    except SandboxError as error:
        send(out, {"type": "refused", "reason": str(error)})
        return

    with open(f"{folder}/flow.json", encoding="utf-8") as file:
        job = json.load(file)
    context = Context(folder, job)

    def report(block_id, summary):
        send(out, {"type": "block", "id": block_id, **summary})

    try:
        saved = run(job["flow"], context, job.get("upto", ""), report)
        if not job.get("upto"):
            for name, (data, descriptions) in saved.items():
                send_dataset(out, name, data, descriptions)
    except FlowError as error:
        send(out, {"type": "end", "ok": False, "reason": str(error)})
        return
    except MemoryError:
        send(
            out,
            {
                "type": "end",
                "ok": False,
                "reason": "Not enough memory. Filter rows out earlier in the flow.",
            },
        )
        return
    except ValueError as error:
        send(out, {"type": "end", "ok": False, "reason": str(error)[:500]})
        return
    send(out, {"type": "end", "ok": True})


if __name__ == "__main__":
    main()
