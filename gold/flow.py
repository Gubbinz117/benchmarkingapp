"""Flows: blocks joined by lines, saved as JSON.

    {"version": 1,
     "blocks": [{"id": "b1", "kind": "read", "x": 40, "y": 60, "settings": {...}}, ...],
     "lines": [{"from": "b1", "port": "out", "to": "b2", "input": 0}, ...]}

`clean` checks what a browser sent, `check` works out each block's columns and problems
before anything runs, and `run` does the work (inside the locked-down flow process).
No Django here.
"""

import json
import re

try:
    from .blocks import BLOCKS, DEFAULTS, MAX_ROWS, NEEDS_LAST, BlockError, kinds_of, plan
    from .blocks import run as run_block
except ImportError:  # in the flow process, which has this folder on its path instead
    from blocks import BLOCKS, DEFAULTS, MAX_ROWS, NEEDS_LAST, BlockError, kinds_of, plan
    from blocks import run as run_block

VERSION = 1
MAX_BLOCKS, MAX_SIZE = 150, 400_000
BLOCK_ID = re.compile(r"b\d{1,6}")
SAMPLE_ROWS, SAMPLE_COLUMNS, SAMPLE_TEXT = 100, 80, 200


class FlowError(Exception):
    """The flow as a whole can't be read or run."""


def blank(kind: str, block_id: str, x: float = 40, y: float = 40) -> dict:
    return {
        "id": block_id,
        "kind": kind,
        "x": x,
        "y": y,
        "settings": json.loads(json.dumps(DEFAULTS.get(kind, {}))),
    }


def clean(flow) -> dict:
    """The flow as stored, or FlowError if it's not a flow."""
    if isinstance(flow, (str, bytes)):
        if len(flow) > MAX_SIZE:
            raise FlowError("The flow is too big.")
        try:
            flow = json.loads(flow)
        except ValueError:
            raise FlowError("The flow couldn't be read.") from None
    if (
        not isinstance(flow, dict)
        or not isinstance(flow.get("blocks"), list)
        or not isinstance(flow.get("lines", []), list)
    ):
        raise FlowError("The flow couldn't be read.")
    if len(json.dumps(flow)) > MAX_SIZE:
        raise FlowError("The flow is too big.")
    if len(flow["blocks"]) > MAX_BLOCKS:
        raise FlowError(f"A flow can have up to {MAX_BLOCKS} blocks.")
    blocks, seen = [], set()
    for block in flow["blocks"]:
        if not isinstance(block, dict):
            raise FlowError("A block couldn't be read.")
        block_id, kind = block.get("id"), block.get("kind")
        if not isinstance(block_id, str) or not BLOCK_ID.fullmatch(block_id) or block_id in seen:
            raise FlowError("A block has a bad id.")
        if kind not in BLOCKS:
            raise FlowError(f"There's no block called {str(kind)[:40]!r}.")
        settings = block.get("settings", {})
        if not isinstance(settings, dict):
            raise FlowError("A block's settings couldn't be read.")
        try:
            x, y = float(block.get("x", 0)), float(block.get("y", 0))
        except TypeError, ValueError:
            raise FlowError("A block's place couldn't be read.") from None
        note = block.get("note", "")
        seen.add(block_id)
        if kind in ("convert", "fill") and settings.get("column") and not settings.get("columns"):
            # These took one column before 2026-12-31, and now take several.
            settings = {**settings, "columns": [settings["column"]]}
            settings.pop("column")
        blocks.append(
            {
                "id": block_id,
                "kind": kind,
                "x": max(0.0, min(x, 20000.0)),
                "y": max(0.0, min(y, 20000.0)),
                "settings": settings,
                **({"note": note[:500]} if isinstance(note, str) and note else {}),
            }
        )
    kinds = {block["id"]: block["kind"] for block in blocks}
    lines, taken = [], set()
    for line in flow.get("lines", []):
        if not isinstance(line, dict):
            raise FlowError("A line couldn't be read.")
        start, end, port, slot = (
            line.get("from"),
            line.get("to"),
            line.get("port", "out"),
            line.get("input", 0),
        )
        if start not in kinds or end not in kinds or start == end:
            raise FlowError("A line joins blocks that aren't there.")
        outputs = BLOCKS[kinds[start]]["outputs"]
        if port not in outputs:
            raise FlowError("A line starts from an output that isn't there.")
        inputs = BLOCKS[kinds[end]]["inputs"]
        limit = 8 if inputs == "many" else inputs
        if not isinstance(slot, int) or isinstance(slot, bool) or not 0 <= slot < limit:
            raise FlowError("A line ends at an input that isn't there.")
        if (end, slot) in taken:
            raise FlowError("Two lines go into the same input.")
        taken.add((end, slot))
        lines.append({"from": start, "port": port, "to": end, "input": slot})
    cleaned = {"version": VERSION, "blocks": blocks, "lines": lines}
    order(cleaned)
    return cleaned


def order(flow: dict) -> list[dict]:
    """Blocks in an order where each comes after the blocks feeding it. FlowError on a loop."""
    blocks = {block["id"]: block for block in flow["blocks"]}
    before = {block_id: set() for block_id in blocks}
    for line in flow["lines"]:
        before[line["to"]].add(line["from"])
    done, result = set(), []
    while len(done) < len(blocks):
        ready = [
            block
            for block_id, block in blocks.items()
            if block_id not in done and before[block_id] <= done
        ]
        if not ready:
            raise FlowError("The lines go round in a loop. Remove one.")
        ready.sort(key=lambda block: (block["y"], block["x"], block["id"]))
        for block in ready:
            done.add(block["id"])
            result.append(block)
    return result


def feeding(flow: dict, block_id: str) -> list:
    """The lines into a block, in input order."""
    return sorted(
        (line for line in flow["lines"] if line["to"] == block_id), key=lambda line: line["input"]
    )


def ancestors(flow: dict, block_id: str) -> set[str]:
    found, waiting = set(), [block_id]
    while waiting:
        current = waiting.pop()
        if current in found:
            continue
        found.add(current)
        waiting += [line["from"] for line in flow["lines"] if line["to"] == current]
    return found


def input_problem(block: dict, lines: list) -> str:
    inputs = BLOCKS[block["kind"]]["inputs"]
    if inputs == "many":
        return "" if lines else "Connect at least one table to this block."
    if len(lines) < inputs:
        names = BLOCKS[block["kind"]].get("input_names")
        missing = [
            names[slot] if names else ""
            for slot in range(inputs)
            if slot not in {line["input"] for line in lines}
        ]
        return (
            f"Connect the {missing[0].lower()} table."
            if names
            else "Connect a table to this block."
        )
    return ""


def check(flow: dict, known: dict) -> dict:
    """Each block's columns and problem, worked out without running anything.

    `known` has "tables" and "datasets" (name -> {column: type}), "councils", and "last"
    (block id -> {output: columns}) from the last run, for columns that depend on the data.
    Returns {block id: {"columns": {output: [[name, type], ...] or None}, "error": text}}.
    """
    result = {}
    for block in order(flow):
        lines = feeding(flow, block["id"])
        info = {"columns": {}, "error": ""}
        result[block["id"]] = info
        problem = input_problem(block, lines)
        inputs = []
        for line in lines:
            source = result[line["from"]]
            columns = source["columns"].get(line["port"])
            if source["error"]:
                problem = problem or "Fix the block before this one first."
            elif columns is None:
                problem = problem or "Run the flow once, so this block knows its columns."
            else:
                inputs.append(dict(columns))
        if problem:
            info["error"] = problem
            continue
        try:
            found = plan(
                block["kind"],
                block["settings"],
                inputs,
                known | {"last": known.get("last", {}).get(block["id"], {})},
            )
        except BlockError as error:
            info["error"] = str(error)
            continue
        info["columns"] = {
            port: None if columns is None else [[name, kind] for name, kind in columns.items()]
            for port, columns in found.items()
        }
    return result


def saved_names(flow: dict) -> list[str]:
    return [
        block["settings"].get("name", "").strip()
        for block in flow["blocks"]
        if block["kind"] == "save" and isinstance(block["settings"].get("name"), str)
    ]


def sample(frame) -> dict:
    """What the page shows of a block's result."""
    shown = frame.iloc[:SAMPLE_ROWS, :SAMPLE_COLUMNS]

    def text(item):
        if item is None or (isinstance(item, float) and item != item):
            return None
        if isinstance(item, bool):
            return item
        if isinstance(item, float):
            return float(f"{item:.10g}")
        if isinstance(item, int):
            return item
        return str(item)[:SAMPLE_TEXT]

    return {
        "rows_total": len(frame),
        "columns": [[str(name), kind] for name, kind in kinds_of(frame).items()],
        "rows": [[text(item) for item in row] for row in shown.itertuples(index=False)],
    }


def run(flow: dict, context, upto: str = "", report=None) -> dict:
    """Run the blocks (only those `upto` needs, if given).

    Returns {dataset name: (frame, descriptions)}.

    `report(block_id, summary)` is told about each block as it finishes. The first problem
    stops the run with FlowError.
    """
    wanted = ancestors(flow, upto) if upto else None
    results, saved = {}, {}
    for block in order(flow):
        if wanted is not None and block["id"] not in wanted:
            continue
        lines = feeding(flow, block["id"])
        problem = input_problem(block, lines)
        if problem:
            raise FlowError(f"{label(block)}: {problem}")
        frames = [results[line["from"]][line["port"]] for line in lines]
        context.block = block["id"]
        try:
            plan(
                block["kind"],
                block["settings"],
                [kinds_of(frame) for frame in frames],
                context.known | {"last": {}},
            )
        except BlockError as error:
            if block["kind"] not in NEEDS_LAST:
                report and report(block["id"], {"error": str(error)})
                raise FlowError(f"{label(block)}: {error}") from None
        try:
            if block["kind"] == "save":
                name = block["settings"]["name"].strip()
                if name in saved:
                    raise BlockError(f"Two blocks save a dataset called {name}.")
                saved[name] = (frames[0], block["settings"].get("descriptions") or {})
                outputs = {}
                report and report(block["id"], sample(frames[0]) | context.take_warnings())
            else:
                outputs = run_block(block["kind"], block["settings"], frames, context)
                for frame in outputs.values():
                    if len(frame) > MAX_ROWS:
                        raise BlockError(
                            f"This makes {len(frame):,} rows. A flow can handle {MAX_ROWS:,}."
                        )
                if report:
                    summary = {port: sample(frame) for port, frame in outputs.items()}
                    report(block["id"], {"outputs": summary} | context.take_warnings())
        except BlockError as error:
            report and report(block["id"], {"error": str(error)})
            raise FlowError(f"{label(block)}: {error}") from None
        except MemoryError:
            report and report(block["id"], {"error": "Not enough memory."})
            raise FlowError(
                f"{label(block)}: not enough memory. Filter rows out earlier in the flow."
            ) from None
        except Exception as error:  # a combination of data the block didn't expect
            report and report(
                block["id"], {"error": f"This block couldn't run ({type(error).__name__})."}
            )
            raise FlowError(
                f"{label(block)}: couldn't run with this data "
                f"({type(error).__name__}: {str(error)[:200]})."
            ) from None
        results[block["id"]] = outputs
    return saved


def label(block: dict) -> str:
    return BLOCKS[block["kind"]]["label"]
