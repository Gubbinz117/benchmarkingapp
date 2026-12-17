"""Run one notebook. Started by runner.py as a separate, locked-down process.

Usage: python -I kernel.py <folder with silver.sqlite3 and cells.json> <memory MB> <CPU seconds>

Results go to standard output: one JSON header per line. A dataset's header is followed by
that many bytes of CSV. Nothing here is trusted by runner.py.
"""

import ast
import contextlib
import io
import json
import linecache
import os
import re
import sys
import sysconfig
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sandbox import SandboxError, lock_down  # noqa: E402

TABLES = ("indicator_values", "indicators", "averages", "expenditure")
MAX_TEXT, MAX_ROWS, MAX_COLUMNS = 20_000, 250_000, 200
SHOWN_ROWS, SHOWN_COLUMNS = 20, 60


class Printed(io.StringIO):
    """Keeps the start of what a cell prints, and drops the rest."""

    def write(self, text):
        if (room := MAX_TEXT - self.tell()) > 0:
            super().write(text[:room])
        return len(text)


class Notebook:
    def __init__(self, folder: str, out):
        self.folder, self.out, self.saved = folder, out, {}

    def load(self, name: str, **equal):
        """Get a silver table, e.g. load("indicator_values", price_basis="real")."""
        import sqlite3

        import pandas

        if name not in TABLES:
            raise ValueError(f"There is no table {name!r}. Choose from {', '.join(TABLES)}.")
        address = f"file:{self.folder}/silver.sqlite3?mode=ro&immutable=1"
        database = sqlite3.connect(address, uri=True)
        with contextlib.closing(database):
            columns = [row[1] for row in database.execute(f"PRAGMA table_info({name})")]
            if unknown := equal.keys() - set(columns):
                raise ValueError(f"{name} has no column {', '.join(sorted(unknown))}.")
            where = " AND ".join(f'"{column}" IS ?' for column in equal) or "1"
            query = f"SELECT * FROM {name} WHERE {where}"
            frame = pandas.read_sql_query(query, database, params=list(equal.values()))
        for column in {"is_latest", "own_figures"} & set(frame.columns):
            frame[column] = frame[column].astype(bool)
        return frame

    def save(self, data, name: str = "result"):
        """Keep a table as one of your datasets, e.g. save(table, "my results")."""
        import pandas

        if isinstance(data, pandas.Series):
            data = data.to_frame()
        if not isinstance(data, pandas.DataFrame):
            raise TypeError("save() needs a table (a pandas DataFrame).")
        name = str(name).strip()
        if not re.fullmatch(r"[\w][\w .()&-]{0,79}", name):
            raise ValueError("Use letters, numbers, spaces and - _ . ( ) & in a dataset's name.")
        if not isinstance(data.index, pandas.RangeIndex):
            named = any(label is not None for label in data.index.names)
            data = data.reset_index(drop=not named)
        data = data.copy()
        data.columns = [
            "_".join(str(part) for part in column if str(part))
            if isinstance(column, tuple)
            else str(column)
            for column in data.columns
        ]
        if len(set(data.columns)) < len(data.columns):
            raise ValueError("Two columns have the same name. Rename one before saving.")
        if not len(data.columns) or len(data.columns) > MAX_COLUMNS or len(data) > MAX_ROWS:
            raise ValueError(
                f"A dataset can have 1 to {MAX_COLUMNS} columns and up to {MAX_ROWS:,} rows. "
                f"This has {len(data.columns)} and {len(data):,}."
            )
        self.saved[name] = data

    def send(self, header: dict, body: bytes = b""):
        self.out.write(json.dumps(header).encode() + b"\n" + body)
        self.out.flush()

    def send_saved(self):
        import pandas

        for name, data in self.saved.items():
            is_number = pandas.api.types.is_numeric_dtype
            is_bool = pandas.api.types.is_bool_dtype
            columns = [
                {"name": label, "number": bool(is_number(kind) and not is_bool(kind))}
                for label, kind in data.dtypes.items()
            ]
            body = data.to_csv(index=False, lineterminator="\n").encode()
            header = {"type": "dataset", "name": name, "columns": columns, "rows": len(data)}
            self.send({**header, "bytes": len(body)}, body)


def describe(value) -> dict:
    """How to show a cell's last value."""
    import pandas

    if isinstance(value, pandas.Series):
        value = value.to_frame()
    if not isinstance(value, pandas.DataFrame):
        return {"value": repr(value)[:MAX_TEXT]}
    shown = value.iloc[:SHOWN_ROWS, :SHOWN_COLUMNS]
    if not isinstance(value.index, pandas.RangeIndex):
        shown = shown.reset_index(allow_duplicates=True)

    def text(item):
        if pandas.api.types.is_scalar(item) and pandas.isna(item):
            return ""
        return f"{item:.6g}" if isinstance(item, float) else str(item)[:200]

    return {
        "table": {
            "columns": [str(column)[:200] for column in shown.columns],
            "rows": [[text(item) for item in row] for row in shown.itertuples(index=False)],
            "size": [len(value), len(value.columns)],
        }
    }


def explain(error: BaseException) -> str:
    """A traceback with only the notebook's own lines."""
    report = traceback.TracebackException.from_exception(error)
    while report:
        report.stack = traceback.StackSummary.from_list(
            [frame for frame in report.stack if frame.filename.startswith("<cell")]
        )
        report = report.__cause__ or report.__context__
    lines = traceback.TracebackException.from_exception(error)
    lines.stack = traceback.StackSummary.from_list(
        [frame for frame in lines.stack if frame.filename.startswith("<cell")]
    )
    return "".join(lines.format(chain=False))[-MAX_TEXT:]


def run_cell(number: int, source: str, scope: dict) -> dict:
    filename = f"<cell {number}>"
    linecache.cache[filename] = (len(source), None, source.splitlines(True), filename)
    printed, result = Printed(), {}
    with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(printed):
        try:
            tree = ast.parse(source, filename)
            last = None
            if tree.body and isinstance(tree.body[-1], ast.Expr):
                last = ast.Expression(tree.body.pop().value)
            exec(compile(tree, filename, "exec"), scope)
            if last is not None:
                value = eval(compile(last, filename, "eval"), scope)
                if value is not None:
                    result = describe(value)
        except MemoryError:
            result = {"error": "This needs more memory than a notebook can use. Load fewer rows."}
        except BaseException as error:  # including SystemExit
            result = {"error": explain(error)}
    return {"text": printed.getvalue(), **result}


def main():
    folder, memory, seconds = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    # Keep the results channel away from anything that writes to standard output.
    out = os.fdopen(os.dup(1), "wb")
    nothing = os.open(os.devnull, os.O_WRONLY)
    os.dup2(nothing, 1)
    with contextlib.suppress(OSError), open("/proc/self/oom_score_adj", "w") as file:
        file.write("1000")  # if the container runs out of memory, stop this first
    os.nice(10)
    places = ("stdlib", "platstdlib", "purelib", "platlib")
    libraries = {sysconfig.get_path(name) for name in places}
    system = ("/usr/lib", "/lib", "/lib64", "/usr/share/zoneinfo", "/etc/localtime")
    devices = ("/dev/null", "/dev/urandom", "/etc/ld.so.cache")
    notebook = Notebook(folder, out)
    try:
        lock_down([*libraries, *system, *devices, folder], memory, seconds)
    except SandboxError as error:
        notebook.send({"type": "refused", "reason": str(error)})
        return

    with open(f"{folder}/cells.json", encoding="utf-8") as file:
        cells = json.load(file)
    scope = {"__name__": "__main__", "load": notebook.load, "save": notebook.save}
    for number, cell in enumerate(cells, 1):
        if cell["kind"] != "code":
            continue
        result = run_cell(number, cell["source"], scope)
        notebook.send({"type": "cell", "index": number - 1, **result})
        if "error" in result:
            notebook.send({"type": "end", "ok": False})
            return
    try:
        notebook.send_saved()
    except MemoryError:
        notebook.send({"type": "end", "ok": False, "reason": "Not enough memory to save."})
        return
    notebook.send({"type": "end", "ok": True})


if __name__ == "__main__":
    main()
