"""The building blocks a flow is made of.

Each block has a form (FIELDS), works out the columns it gives from the columns it gets
(`columns`), and does its work on pandas DataFrames (`run`). Column names only ever come from
the columns that reach a block, and values are never run as code. No Django here: this also
runs inside the locked-down flow process.
"""

import re

try:
    from .formula import FLAG, NUMBER, TEXT, FormulaError, check, evaluate, parse
except ImportError:  # in the flow process, which has this folder on its path instead
    from formula import FLAG, NUMBER, TEXT, FormulaError, check, evaluate, parse

MAX_ROWS = 1_000_000  # inside a flow; saved datasets have their own limit
MAX_LIST = 200  # items in one setting
TESTS = {
    "=": "is",
    "!=": "isn't",
    ">": "is more than",
    ">=": "is at least",
    "<": "is less than",
    "<=": "is at most",
    "one of": "is one of (separate with ;)",
    "contains": "contains",
    "starts": "starts with",
    "blank": "is blank",
    "filled": "isn't blank",
    "true": "is true",
    "false": "is false",
}
HOWS = {
    "count": "Count of rows",
    "sum": "Sum",
    "mean": "Mean",
    "median": "Median",
    "min": "Lowest",
    "max": "Highest",
    "first": "First",
    "last": "Last",
    "distinct": "Number of different values",
}
TABLES = {
    "indicator_values": "Indicator values",
    "indicators": "Indicators",
    "averages": "Averages",
    "expenditure": "Expenditure",
    "council_spending": "Council spending in detail (LFR)",
    "source": "Another source's table",
    "dataset": "One of your datasets",
}
SOURCE_KEY = re.compile(r"^[a-z0-9_]{1,30}\.[a-z0-9_]{1,80}$")


def source_name(key: str) -> str:
    """A source table's name in a flow's copy of the data, such as source__ci__services."""
    if not SOURCE_KEY.match(key):
        raise BlockError("Choose one of the sources' tables.")
    return "source__" + key.replace(".", "__")


class BlockError(Exception):
    """Something to fix in a block's settings, shown beside it."""


# The forms. Field types: table, dataset, choice, text, number, column, columns, formula,
# conditions, sorts, measures, renames, pairs, descriptions, notes.
BLOCKS = {
    "read": {
        "group": "Read",
        "label": "Read",
        "help": "Start from a table of your own clean data, or one of your datasets.",
        "inputs": 0,
        "fields": [
            {"name": "table", "label": "Table", "type": "choice", "choices": TABLES},
            {
                "name": "dataset",
                "label": "Dataset",
                "type": "dataset",
                "when": ["table", "dataset"],
            },
            {
                "name": "price_basis",
                "label": "Money in",
                "type": "choice",
                "choices": {"real": "Real terms", "cash": "Cash", "": "Both"},
                "when": ["table", "indicator_values", "averages"],
            },
            {
                "name": "service_area",
                "label": "Return",
                "type": "area",
                "when": ["table", "council_spending"],
            },
            {
                "name": "source_table",
                "label": "Source's table",
                "type": "source",
                "when": ["table", "source"],
            },
        ],
    },
    "filter": {
        "group": "Rows",
        "label": "Filter",
        "help": "Keep the rows that pass the tests.",
        "fields": [
            {
                "name": "match",
                "label": "Keep rows that pass",
                "type": "choice",
                "choices": {"all": "every test", "any": "any test"},
            },
            {"name": "conditions", "label": "Tests", "type": "conditions", "choices": TESTS},
        ],
    },
    "top": {
        "group": "Rows",
        "label": "Keep top or bottom",
        "help": "Keep the rows with the highest or lowest values, in each group if you choose.",
        "fields": [
            {
                "name": "which",
                "label": "Keep",
                "type": "choice",
                "choices": {"top": "the highest", "bottom": "the lowest"},
            },
            {"name": "count", "label": "How many", "type": "number"},
            {"name": "column", "label": "Of", "type": "column", "kinds": [NUMBER, TEXT]},
            {"name": "within", "label": "In each group of", "type": "columns", "optional": True},
        ],
    },
    "distinct": {
        "group": "Rows",
        "label": "Remove duplicates",
        "help": "Keep the first row for each combination of the chosen columns, or of all of them.",
        "fields": [{"name": "columns", "label": "Columns", "type": "columns", "optional": True}],
    },
    "sort": {
        "group": "Rows",
        "label": "Sort",
        "help": "Put the rows in order. Blanks go last.",
        "fields": [{"name": "sorts", "label": "Sort by", "type": "sorts"}],
    },
    "select": {
        "group": "Columns",
        "label": "Keep or remove columns",
        "help": "Keep only the chosen columns, in that order, or remove them.",
        "fields": [
            {
                "name": "mode",
                "label": "",
                "type": "choice",
                "choices": {"keep": "Keep only these", "remove": "Remove these"},
            },
            {"name": "columns", "label": "Columns", "type": "columns"},
        ],
    },
    "rename": {
        "group": "Columns",
        "label": "Rename",
        "help": "Give columns new names.",
        "fields": [{"name": "renames", "label": "Columns", "type": "renames"}],
    },
    "convert": {
        "group": "Columns",
        "label": "Change type",
        "help": (
            "Treat a column as numbers, text or true/false. "
            "Values that can't be turned into numbers become blank."
        ),
        "fields": [
            {"name": "column", "label": "Column", "type": "column"},
            {
                "name": "to",
                "label": "To",
                "type": "choice",
                "choices": {NUMBER: "Numbers", TEXT: "Text", FLAG: "True or false"},
            },
        ],
    },
    "fill": {
        "group": "Columns",
        "label": "Fill blanks",
        "help": "Put a value in the blank cells of a column, or the value from the row above.",
        "fields": [
            {"name": "column", "label": "Column", "type": "column"},
            {
                "name": "method",
                "label": "With",
                "type": "choice",
                "choices": {"value": "this value", "above": "the value above"},
            },
            {"name": "value", "label": "Value", "type": "text", "when": ["method", "value"]},
            {
                "name": "within",
                "label": "Only within groups of",
                "type": "columns",
                "optional": True,
                "when": ["method", "above"],
            },
        ],
    },
    "split": {
        "group": "Columns",
        "label": "Split text",
        "help": "Take one part of a text column, such as 2024 from 2024-25.",
        "fields": [
            {"name": "column", "label": "Column", "type": "column", "kinds": [TEXT]},
            {"name": "separator", "label": "Split at", "type": "text"},
            {"name": "part", "label": "Part (1 is the first, -1 the last)", "type": "number"},
            {"name": "name", "label": "New column", "type": "text"},
        ],
    },
    "join_text": {
        "group": "Columns",
        "label": "Join text",
        "help": "Put several columns together as text, in one new column.",
        "fields": [
            {"name": "columns", "label": "Columns", "type": "columns"},
            {"name": "separator", "label": "Between them", "type": "text", "optional": True},
            {"name": "name", "label": "New column", "type": "text"},
        ],
    },
    "calculate": {
        "group": "Calculate",
        "label": "Calculate",
        "help": "A new column (or a changed one) from a formula.",
        "fields": [
            {"name": "name", "label": "Column", "type": "text"},
            {"name": "formula", "label": "Formula", "type": "formula"},
        ],
    },
    "join": {
        "group": "Combine",
        "label": "Join",
        "help": "Put two tables side by side, matching rows on key columns.",
        "inputs": 2,
        "input_names": ["Left", "Right"],
        "fields": [
            {
                "name": "how",
                "label": "Keep",
                "type": "choice",
                "choices": {
                    "inner": "rows that match on both sides",
                    "left": "every left row",
                    "outer": "every row from both sides",
                },
            },
            {"name": "pairs", "label": "Match", "type": "pairs"},
        ],
    },
    "append": {
        "group": "Combine",
        "label": "Append",
        "help": "Put tables one under the other. Columns are matched by name.",
        "inputs": "many",
        "fields": [],
    },
    "group": {
        "group": "Summarise",
        "label": "Group and summarise",
        "help": "One row for each group, with figures worked out from its rows.",
        "fields": [
            {"name": "by", "label": "Group by", "type": "columns", "optional": True},
            {"name": "measures", "label": "Figures", "type": "measures", "choices": HOWS},
        ],
    },
    "pivot": {
        "group": "Summarise",
        "label": "Pivot",
        "help": "Turn the values of one column into columns, such as a column for each year.",
        "fields": [
            {"name": "rows", "label": "One row for each", "type": "columns"},
            {"name": "names", "label": "New columns from", "type": "column"},
            {"name": "values", "label": "Values from", "type": "column"},
            {
                "name": "how",
                "label": "If there's more than one",
                "type": "choice",
                "choices": {
                    key: HOWS[key] for key in ("first", "sum", "mean", "min", "max", "count")
                },
            },
        ],
    },
    "unpivot": {
        "group": "Summarise",
        "label": "Unpivot",
        "help": "Turn columns into rows: one row for each of the chosen columns.",
        "fields": [
            {"name": "columns", "label": "Columns to turn into rows", "type": "columns"},
            {"name": "names_as", "label": "Name column", "type": "text"},
            {"name": "values_as", "label": "Value column", "type": "text"},
        ],
    },
    "rank": {
        "group": "Benchmarking",
        "label": "Rank",
        "help": "Number the rows 1, 2, 3 by a value, in each group. Equal values share a rank.",
        "fields": [
            {"name": "column", "label": "Rank by", "type": "column", "kinds": [NUMBER]},
            {
                "name": "best",
                "label": "1 is the",
                "type": "choice",
                "choices": {"highest": "highest", "lowest": "lowest"},
            },
            {"name": "within", "label": "In each group of", "type": "columns", "optional": True},
            {"name": "name", "label": "New column", "type": "text"},
        ],
    },
    "change": {
        "group": "Benchmarking",
        "label": "Change since",
        "help": "How much a value changed since an earlier row of its group, such as last year.",
        "fields": [
            {"name": "column", "label": "Value", "type": "column", "kinds": [NUMBER]},
            {"name": "order", "label": "In order of", "type": "column"},
            {"name": "within", "label": "For each", "type": "columns", "optional": True},
            {
                "name": "since",
                "label": "Since",
                "type": "choice",
                "choices": {"previous": "the row before", "first": "the first row"},
            },
            {
                "name": "how",
                "label": "As",
                "type": "choice",
                "choices": {
                    "difference": "the difference",
                    "percent": "a share of the earlier value (0.1 is 10%)",
                    "earlier": "the earlier value itself",
                },
            },
            {"name": "name", "label": "New column", "type": "text"},
        ],
    },
    "share": {
        "group": "Benchmarking",
        "label": "Share of a total",
        "help": "Each row's value as a part of its group's total (0.25 is a quarter).",
        "fields": [
            {"name": "column", "label": "Value", "type": "column", "kinds": [NUMBER]},
            {"name": "within", "label": "Total of each", "type": "columns", "optional": True},
            {"name": "name", "label": "New column", "type": "text"},
        ],
    },
    "group_figure": {
        "group": "Benchmarking",
        "label": "Group figure",
        "help": "Add a figure for each row's group, such as the family group median.",
        "fields": [
            {
                "name": "how",
                "label": "Figure",
                "type": "choice",
                "choices": {
                    key: HOWS[key] for key in ("median", "mean", "min", "max", "sum", "count")
                },
            },
            {"name": "column", "label": "Of", "type": "column", "kinds": [NUMBER]},
            {"name": "within", "label": "In each group of", "type": "columns"},
            {"name": "name", "label": "New column", "type": "text"},
        ],
    },
    "report_data": {
        "group": "Benchmarking",
        "label": "Ready-made report data",
        "help": "Everything the ready-made report shows for one council, worked out as before.",
        "inputs": 0,
        "outputs": ["Latest", "Trends", "Family comparison", "Family groups"],
        "fields": [
            {"name": "council", "label": "Council", "type": "council"},
            {
                "name": "basis",
                "label": "Money in",
                "type": "choice",
                "choices": {"real": "Real terms", "cash": "Cash"},
            },
            {"name": "years", "label": "Years in trends", "type": "number"},
            {
                "name": "notes",
                "label": "A line under a theme's title",
                "type": "notes",
                "optional": True,
            },
        ],
    },
    "save": {
        "group": "Write",
        "label": "Save dataset",
        "help": "Keep the table as one of your datasets, for reports, the API and other flows.",
        "outputs": [],
        "fields": [
            {"name": "name", "label": "Dataset name", "type": "text"},
            {
                "name": "descriptions",
                "label": "What the columns mean",
                "type": "descriptions",
                "optional": True,
            },
        ],
    },
}
for spec in BLOCKS.values():
    spec.setdefault("inputs", 1)
    spec.setdefault("outputs", ["out"])

DATASET_NAME = re.compile(r"[\w][\w .()&-]{0,79}")
DEFAULTS = {
    "read": {"table": "indicator_values", "price_basis": "real"},
    "filter": {"match": "all", "conditions": [{"column": "", "test": "=", "value": ""}]},
    "top": {"which": "top", "count": 5},
    "select": {"mode": "keep", "columns": []},
    "fill": {"method": "value", "value": ""},
    "split": {"separator": "-", "part": 1},
    "join_text": {"separator": " "},
    "convert": {"to": NUMBER},
    "join": {"how": "left", "pairs": [{"left": "", "right": ""}]},
    "group": {"measures": [{"column": "", "how": "mean", "name": ""}]},
    "pivot": {"how": "first"},
    "unpivot": {"names_as": "column", "values_as": "value"},
    "rank": {"best": "highest", "name": "rank"},
    "change": {"since": "previous", "how": "difference", "name": "change"},
    "share": {"name": "share"},
    "group_figure": {"how": "median", "within": [], "name": "group_median"},
    "report_data": {"basis": "real", "years": 10},
    "sort": {"sorts": [{"column": "", "descending": False}]},
    "calculate": {"name": "", "formula": ""},
    "save": {"name": "", "descriptions": {}},
}


def text(settings: dict, name: str, label: str, optional=False, limit=200) -> str:
    value = settings.get(name, "")
    if not isinstance(value, str):
        raise BlockError(f"{label} should be text.")
    value = value.strip()
    if not value and not optional:
        raise BlockError(f"Fill in {label.lower()}.")
    if len(value) > limit:
        raise BlockError(f"{label} is too long.")
    return value


def whole(settings: dict, name: str, label: str, low: int, high: int) -> int:
    value = settings.get(name)
    if isinstance(value, str) and re.fullmatch(r"-?\d+", value.strip()):
        value = int(value)
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise BlockError(f"{label} should be a whole number from {low} to {high}.")
    return value


def choice(settings: dict, name: str, options, label: str) -> str:
    value = settings.get(name)
    if value not in options:
        raise BlockError(f"Choose {label.lower()}.")
    return value


def column(settings: dict, name: str, columns: dict, label: str, kinds=None) -> str:
    value = settings.get(name)
    if not value:
        raise BlockError(f"Choose {label.lower()}.")
    if value not in columns:
        raise BlockError(f"{label}: the column {value!r} doesn't reach this block.")
    if kinds and columns[value] not in kinds:
        raise BlockError(f"{label}: {value} isn't a column of {' or '.join(kinds)}s.")
    return value


def column_list(settings: dict, name: str, columns: dict, label: str, optional=False) -> list:
    values = settings.get(name) or []
    if not isinstance(values, list) or len(values) > MAX_LIST:
        raise BlockError(f"{label}: choose up to {MAX_LIST} columns.")
    if not values and not optional:
        raise BlockError(f"{label}: choose at least one column.")
    for value in values:
        if value not in columns:
            raise BlockError(f"{label}: the column {value!r} doesn't reach this block.")
    if len(set(values)) < len(values):
        raise BlockError(f"{label}: a column is chosen twice.")
    return values


def items(settings: dict, name: str, label: str, optional=False) -> list[dict]:
    values = settings.get(name) or []
    if not isinstance(values, list) or len(values) > MAX_LIST:
        raise BlockError(f"{label}: up to {MAX_LIST} lines.")
    if not all(isinstance(value, dict) for value in values):
        raise BlockError(f"{label}: unreadable.")
    if not values and not optional:
        raise BlockError(f"{label}: add at least one.")
    return values


def new_name(value: str, label: str = "New column") -> str:
    value = (value or "").strip() if isinstance(value, str) else ""
    if not value:
        raise BlockError(f"Fill in {label.lower()}.")
    if len(value) > 100:
        raise BlockError(f"{label} is too long.")
    return value


def typed(value: str, kind: str):
    """A value typed into a form, as the column's type."""
    if kind == NUMBER:
        cleaned = re.sub(r"[£,%\s]", "", value)
        try:
            return float(cleaned)
        except ValueError:
            raise BlockError(f"{value!r} isn't a number.") from None
    if kind == FLAG:
        if value.lower() not in ("true", "false", "yes", "no"):
            raise BlockError(f"{value!r} isn't true or false.")
        return value.lower() in ("true", "yes")
    return value


def plan(kind: str, settings: dict, inputs: list[dict], known: dict) -> dict:
    """Check the settings and work out the columns each output gives.

    `inputs` are the columns reaching the block (name -> type), one dict per input.
    `known` has the tables and datasets that can be read, and columns from the last run for
    blocks whose columns depend on the data. Returns {output: columns, or None if unknown}.
    Raises BlockError.
    """
    columns = inputs[0] if inputs else {}
    out = dict(columns)
    match kind:
        case "read":
            table = choice(settings, "table", TABLES, "a table")
            if table == "dataset":
                name = settings.get("dataset")
                if name not in known["datasets"]:
                    raise BlockError(
                        "Choose one of your datasets. It may have been renamed or deleted."
                    )
                return {"out": dict(known["datasets"][name])}
            if table == "source":
                key = settings.get("source_table", "")
                if key not in known.get("sources", {}):
                    raise BlockError(
                        "Choose one of the sources' tables. It may have been renamed or removed."
                    )
                return {"out": dict(known["sources"][key]["columns"])}
            if table in ("indicator_values", "averages"):
                choice(settings, "price_basis", ("real", "cash", ""), "the money basis")
            if table == "council_spending" and settings.get("service_area"):
                choice(settings, "service_area", known.get("areas", ()), "a return")
            return {"out": dict(known["tables"][table])}
        case "filter":
            choice(settings, "match", ("all", "any"), "how tests combine")
            for line in items(settings, "conditions", "Tests"):
                name = column(line, "column", columns, "Column")
                test = choice(line, "test", TESTS, "a test")
                if test in ("true", "false") and columns[name] != FLAG:
                    raise BlockError(f"{name} isn't true or false.")
                if test in ("contains", "starts") and columns[name] != TEXT:
                    raise BlockError(f"{name} isn't text.")
                if test not in ("blank", "filled", "true", "false"):
                    value = line.get("value", "")
                    if not isinstance(value, str) or len(value) > 2000:
                        raise BlockError("A test's value is too long.")
                    for part in value.split(";") if test == "one of" else [value]:
                        if test != "=" or part.strip():
                            typed(
                                part.strip(),
                                columns[name] if test not in ("contains", "starts") else TEXT,
                            )
        case "top":
            choice(settings, "which", ("top", "bottom"), "highest or lowest")
            whole(settings, "count", "How many", 1, 100_000)
            column(settings, "column", columns, "Of", [NUMBER, TEXT])
            column_list(settings, "within", columns, "Groups", optional=True)
        case "distinct":
            column_list(settings, "columns", columns, "Columns", optional=True)
        case "sort":
            for line in items(settings, "sorts", "Sort by"):
                column(line, "column", columns, "Sort by")
        case "select":
            mode = choice(settings, "mode", ("keep", "remove"), "keep or remove")
            chosen = column_list(settings, "columns", columns, "Columns")
            if mode == "keep":
                out = {name: columns[name] for name in chosen}
            else:
                out = {name: kind for name, kind in columns.items() if name not in chosen}
                if not out:
                    raise BlockError("That would remove every column.")
        case "rename":
            out = {}
            renames = {}
            for line in items(settings, "renames", "Columns"):
                renames[column(line, "column", columns, "Column")] = new_name(
                    line.get("name"), "New name"
                )
            for name, kind in columns.items():
                wanted = renames.get(name, name)
                if wanted in out:
                    raise BlockError(f"Two columns would be called {wanted}.")
                out[wanted] = kind
        case "convert":
            name = column(settings, "column", columns, "Column")
            out[name] = choice(settings, "to", (NUMBER, TEXT, FLAG), "a type")
        case "fill":
            name = column(settings, "column", columns, "Column")
            if choice(settings, "method", ("value", "above"), "what to fill with") == "value":
                typed(text(settings, "value", "Value"), columns[name])
            else:
                column_list(settings, "within", columns, "Groups", optional=True)
        case "split":
            column(settings, "column", columns, "Column", [TEXT])
            if not isinstance(settings.get("separator"), str) or not settings["separator"]:
                raise BlockError("Fill in where to split.")
            part = whole(settings, "part", "Part", -100, 100)
            if part == 0:
                raise BlockError("Part 1 is the first, -1 the last. There's no part 0.")
            out[new_name(settings.get("name"))] = TEXT
        case "join_text":
            column_list(settings, "columns", columns, "Columns")
            if not isinstance(settings.get("separator", ""), str):
                raise BlockError("Between them should be text.")
            out[new_name(settings.get("name"))] = TEXT
        case "calculate":
            name = new_name(settings.get("name"))
            source = settings.get("formula", "")
            if not isinstance(source, str) or not source.strip():
                raise BlockError("Fill in a formula.")
            try:
                kind_found = check(parse(source), columns)
            except FormulaError as problem:
                raise BlockError(str(problem)) from None
            out[name] = kind_found if kind_found != "blank" else TEXT
        case "join":
            left, right = inputs[0], inputs[1]
            choice(settings, "how", ("inner", "left", "outer"), "which rows to keep")
            pairs = items(settings, "pairs", "Match")
            for pair in pairs:
                a = column(pair, "left", left, "Left column")
                b = column(pair, "right", right, "Right column")
                if left[a] != right[b]:
                    raise BlockError(
                        f"{a} and {b} are different types. Change one with Change type."
                    )
            keys = {pair["right"] for pair in pairs if pair["right"] == pair["left"]}
            out = dict(left)
            for name, kind in right.items():
                if name in keys:
                    continue
                out[name if name not in out else f"{name}_right"] = kind
        case "append":
            out = {}
            for one in inputs:
                for name, kind in one.items():
                    out[name] = kind if out.get(name, kind) == kind else TEXT
        case "group":
            by = column_list(settings, "by", columns, "Group by", optional=True)
            out = {name: columns[name] for name in by}
            for line in items(settings, "measures", "Figures"):
                how = choice(line, "how", HOWS, "a figure")
                if how != "count":
                    source = column(line, "column", columns, "Figure of")
                    if how in ("sum", "mean", "median") and columns[source] != NUMBER:
                        raise BlockError(f"{HOWS[how]} needs numbers, and {source} isn't.")
                name = new_name(
                    line.get("name") or f"{how}_{line.get('column', 'rows')}", "Figure name"
                )
                if name in out:
                    raise BlockError(f"Two columns would be called {name}.")
                kind_found = (
                    NUMBER
                    if how in ("count", "sum", "mean", "median", "distinct")
                    else columns[source]
                )
                out[name] = kind_found
        case "pivot":
            rows = column_list(settings, "rows", columns, "One row for each")
            names = column(settings, "names", columns, "New columns from")
            values = column(settings, "values", columns, "Values from")
            if names in rows or values in rows or names == values:
                raise BlockError("Use different columns for rows, new columns and values.")
            how = choice(
                settings,
                "how",
                ("first", "sum", "mean", "min", "max", "count"),
                "what to do with more than one",
            )
            if how in ("sum", "mean") and columns[values] != NUMBER:
                raise BlockError(f"{HOWS[how]} needs numbers.")
            return {"out": known.get("last", {}).get("out")}
        case "unpivot":
            chosen = column_list(settings, "columns", columns, "Columns")
            names_as = new_name(settings.get("names_as"), "Name column")
            values_as = new_name(settings.get("values_as"), "Value column")
            out = {name: kind for name, kind in columns.items() if name not in chosen}
            if names_as in out or values_as in out or names_as == values_as:
                raise BlockError("Choose new names for the name and value columns.")
            kinds = {columns[name] for name in chosen}
            out[names_as], out[values_as] = TEXT, kinds.pop() if len(kinds) == 1 else TEXT
        case "rank" | "share" | "group_figure":
            column(settings, "column", columns, "Value", [NUMBER])
            column_list(settings, "within", columns, "Groups", optional=kind != "group_figure")
            if kind == "rank":
                choice(settings, "best", ("highest", "lowest"), "which is first")
            if kind == "group_figure":
                choice(
                    settings, "how", ("median", "mean", "min", "max", "sum", "count"), "a figure"
                )
            out[new_name(settings.get("name"))] = NUMBER
        case "change":
            column(settings, "column", columns, "Value", [NUMBER])
            column(settings, "order", columns, "In order of")
            column_list(settings, "within", columns, "For each", optional=True)
            choice(settings, "since", ("previous", "first"), "since when")
            choice(settings, "how", ("difference", "percent", "earlier"), "how to show it")
            out[new_name(settings.get("name"))] = NUMBER
        case "report_data":
            council = settings.get("council")
            if council not in known.get("councils", ()):
                raise BlockError("Choose a council.")
            choice(settings, "basis", ("real", "cash"), "the money basis")
            whole(settings, "years", "Years in trends", 1, 50)
            for line in items(settings, "notes", "Lines under titles", optional=True):
                text(line, "theme", "Theme")
                text(line, "note", "Line", limit=1000)
            last = known.get("last", {})
            return {port: last.get(port) for port in BLOCKS[kind]["outputs"]}
        case "save":
            name = text(settings, "name", "Dataset name", limit=80)
            if not DATASET_NAME.fullmatch(name):
                raise BlockError(
                    "Use letters, numbers, spaces and - _ . ( ) & in a dataset's name."
                )
            descriptions = settings.get("descriptions") or {}
            if not isinstance(descriptions, dict) or any(
                not isinstance(value, str) or len(value) > 500 for value in descriptions.values()
            ):
                raise BlockError("A column description is too long.")
            if not columns:
                raise BlockError("There are no columns to save.")
            return {}
        case _:
            raise BlockError("This kind of block doesn't exist.")
    return {"out": out}


def kinds_of(frame) -> dict:
    import pandas

    found = {}
    for name, dtype in frame.dtypes.items():
        if pandas.api.types.is_bool_dtype(dtype):
            found[name] = FLAG
        elif pandas.api.types.is_numeric_dtype(dtype):
            found[name] = NUMBER
        else:
            sample = frame[name].dropna()
            sample = sample[sample.map(lambda item: item != "")]
            if len(sample) and sample.map(lambda item: isinstance(item, bool)).all():
                found[name] = FLAG
            else:
                found[name] = TEXT
    return found


def as_kind(series, kind):
    import pandas

    if kind == NUMBER:
        return pandas.to_numeric(series, errors="coerce").astype("float64")
    if kind == FLAG:
        words = {"true": True, "yes": True, "1": True, "false": False, "no": False, "0": False}

        def one(item):
            if item is None or item != item or item == "":
                return None
            if isinstance(item, str):
                return words.get(item.strip().lower())
            return bool(item)

        return series.map(one).astype("object")

    def as_text(item):
        if item is None or item != item:
            return None
        if isinstance(item, bool):
            return "true" if item else "false"
        if isinstance(item, float) and item.is_integer():
            return str(int(item))
        return str(item)

    return series.map(as_text).astype("object")


def run(kind: str, settings: dict, frames: list, context) -> dict:
    """Do a block's work. `frames` are the DataFrames reaching it; returns {output: frame}."""
    import pandas

    frame = frames[0] if frames else None
    columns = kinds_of(frame) if frame is not None else {}
    match kind:
        case "read":
            if settings["table"] == "dataset":
                return {"out": context.read_dataset(settings["dataset"])}
            if settings["table"] == "source":
                return {"out": context.read_table(source_name(settings["source_table"]), {})}
            equal = {}
            if settings["table"] in ("indicator_values", "averages") and settings.get(
                "price_basis"
            ):
                equal["price_basis"] = settings["price_basis"]
            if settings["table"] == "council_spending" and settings.get("service_area"):
                equal["service_area"] = settings["service_area"]
            return {"out": context.read_table(settings["table"], equal)}
        case "filter":
            tests = []
            for line in settings["conditions"]:
                series, test = frame[line["column"]], line["test"]
                value = line.get("value", "")
                kind_of = columns[line["column"]]
                empty = series.isna() | (series.astype("object") == "")
                if test == "blank":
                    tests.append(empty)
                elif test == "filled":
                    tests.append(~empty)
                elif test in ("true", "false"):
                    tests.append(
                        series.map(
                            lambda item, want=(test == "true"): (
                                item is not None and item == item and bool(item) == want
                            )
                        )
                    )
                elif test in ("contains", "starts"):
                    texts = series.astype("object").where(~empty, "")
                    method = "contains" if test == "contains" else "startswith"
                    if method == "contains":
                        tests.append(
                            texts.map(lambda item, part=value: part.lower() in str(item).lower())
                        )
                    else:
                        tests.append(
                            texts.map(
                                lambda item, part=value: str(item).lower().startswith(part.lower())
                            )
                        )
                elif test == "one of":
                    wanted = {typed(part.strip(), kind_of) for part in value.split(";")}
                    if kind_of == TEXT:
                        lowered = {str(item).lower() for item in wanted}
                        tests.append(
                            series.map(
                                lambda item, want=lowered: (
                                    isinstance(item, str) and item.lower() in want
                                )
                            )
                        )
                    else:
                        tests.append(series.isin(wanted) & ~empty)
                else:
                    if test in ("=", "!=") and not value.strip():
                        tests.append(empty if test == "=" else ~empty)
                        continue
                    wanted = typed(value.strip(), kind_of)
                    if kind_of == TEXT and test in ("=", "!="):
                        lowered = wanted.lower()
                        same = series.astype("object").map(
                            lambda item, want=lowered: (
                                isinstance(item, str) and item.lower() == want
                            )
                        )
                        tests.append(same if test == "=" else ~same)
                        continue
                    compare = {
                        "=": series.eq,
                        "!=": series.ne,
                        ">": series.gt,
                        ">=": series.ge,
                        "<": series.lt,
                        "<=": series.le,
                    }[test]
                    tests.append(compare(wanted) & (~empty if test != "!=" else True))
            if not tests:
                return {"out": frame}
            keep = tests[0].astype(bool)
            for test in tests[1:]:
                keep = (
                    (keep & test.astype(bool))
                    if settings["match"] == "all"
                    else (keep | test.astype(bool))
                )
            return {"out": frame[keep.values].reset_index(drop=True)}
        case "top":
            within = settings.get("within") or []
            ordered = frame.sort_values(
                settings["column"],
                ascending=settings["which"] == "bottom",
                na_position="last",
                kind="stable",
            )
            count = int(settings["count"])
            kept = (
                ordered.groupby(within, sort=False, dropna=False).head(count)
                if within
                else ordered.head(count)
            )
            return {"out": kept.reset_index(drop=True)}
        case "distinct":
            chosen = settings.get("columns") or None
            return {"out": frame.drop_duplicates(chosen).reset_index(drop=True)}
        case "sort":
            names = [line["column"] for line in settings["sorts"]]
            ascending = [not line.get("descending") for line in settings["sorts"]]
            result = frame
            for name, up in reversed(list(zip(names, ascending, strict=True))):
                result = result.sort_values(name, ascending=up, na_position="last", kind="stable")
            return {"out": result.reset_index(drop=True)}
        case "select":
            if settings["mode"] == "keep":
                return {"out": frame[settings["columns"]]}
            return {"out": frame.drop(columns=settings["columns"])}
        case "rename":
            return {
                "out": frame.rename(
                    columns={line["column"]: line["name"].strip() for line in settings["renames"]}
                )
            }
        case "convert":
            result = frame.copy()
            result[settings["column"]] = as_kind(result[settings["column"]], settings["to"])
            return {"out": result}
        case "fill":
            result, name = frame.copy(), settings["column"]
            empty = result[name].isna() | (result[name].astype("object") == "")
            if settings["method"] == "value":
                value = typed(settings["value"].strip(), columns[name])
                result[name] = result[name].astype("object").where(~empty, value)
                if columns[name] == NUMBER:
                    result[name] = result[name].astype("float64")
            else:
                cleaned = result[name].where(~empty)
                within = settings.get("within") or []
                result[name] = (
                    cleaned.groupby([result[item] for item in within], dropna=False).ffill()
                    if within
                    else cleaned.ffill()
                )
            return {"out": result}
        case "split":
            result, part = frame.copy(), int(settings["part"])

            def piece(item):
                if not isinstance(item, str):
                    return None
                parts = item.split(settings["separator"])
                index = part - 1 if part > 0 else part
                return parts[index].strip() if -len(parts) <= index < len(parts) else None

            result[settings["name"].strip()] = (
                result[settings["column"]].map(piece).astype("object")
            )
            return {"out": result}
        case "join_text":
            result = frame.copy()
            parts = [as_kind(result[name], TEXT).fillna("") for name in settings["columns"]]
            joined = parts[0]
            for part in parts[1:]:
                joined = joined + settings.get("separator", "") + part
            result[settings["name"].strip()] = joined
            return {"out": result}
        case "calculate":
            result = frame.copy()
            result[settings["name"].strip()] = evaluate(parse(settings["formula"]), frame).values
            return {"out": result}
        case "join":
            left, right = frames
            pairs = settings["pairs"]
            left_keys = [pair["left"] for pair in pairs]
            right_keys = [pair["right"] for pair in pairs]
            if right[right_keys].duplicated().any() and left[left_keys].duplicated().any():
                context.warn("Key values repeat on both sides, so rows are matched many to many.")
            same = {pair["right"] for pair in pairs if pair["left"] == pair["right"]}
            renamed = {
                name: f"{name}_right"
                for name in right.columns
                if name in left.columns and name not in same
            }
            right = right.rename(columns=renamed)
            right_keys = [renamed.get(name, name) for name in right_keys]
            result = left.merge(
                right,
                how=settings["how"],
                left_on=left_keys,
                right_on=right_keys,
                suffixes=("", "_right"),
            )
            extra = [
                name for name, other in zip(left_keys, right_keys, strict=True) if name != other
            ]
            if settings["how"] == "outer":
                for name, other in zip(left_keys, right_keys, strict=True):
                    if name != other:
                        result[name] = result[name].where(result[name].notna(), result[other])
            if extra:
                result = result.drop(
                    columns=[
                        other
                        for name, other in zip(left_keys, right_keys, strict=True)
                        if name != other
                    ]
                )
            return {"out": result.reset_index(drop=True)}
        case "append":
            return {"out": pandas.concat(frames, ignore_index=True, sort=False)}
        case "group":
            by = settings.get("by") or []
            parts = {}
            grouped = frame.groupby(by, sort=True, dropna=False) if by else None
            for line in settings["measures"]:
                how = line["how"]
                name = (line.get("name") or "").strip() or f"{how}_{line.get('column', 'rows')}"
                if grouped is None:
                    series = frame[line["column"]] if how != "count" else frame
                    value = len(frame) if how == "count" else summarise(series, how)
                    parts[name] = pandas.Series([value])
                elif how == "count":
                    parts[name] = grouped.size()
                else:
                    parts[name] = grouped[line["column"]].agg(
                        lambda values, how=how: summarise(values, how)
                    )
            result = pandas.DataFrame(parts)
            if grouped is not None:
                result = result.reset_index()
            return {"out": result}
        case "pivot":
            names = frame[settings["names"]].map(
                lambda item: (
                    ""
                    if item is None or item != item
                    else (
                        str(int(item))
                        if isinstance(item, float) and item.is_integer()
                        else str(item)
                    )
                )
            )
            table = frame.assign(**{settings["names"]: names})
            how = settings["how"]
            result = table.pivot_table(
                index=settings["rows"],
                columns=settings["names"],
                values=settings["values"],
                aggfunc=(lambda values, how=how: summarise(values, how)),
                dropna=False,
                sort=True,
            )
            result.columns = [str(name) for name in result.columns]
            if len(result.columns) > 500:
                raise BlockError("That makes more than 500 columns.")
            return {"out": result.reset_index()}
        case "unpivot":
            keep = [name for name in frame.columns if name not in settings["columns"]]
            result = frame.melt(
                id_vars=keep,
                value_vars=settings["columns"],
                var_name=settings["names_as"].strip(),
                value_name=settings["values_as"].strip(),
            )
            return {"out": result}
        case "rank":
            result, within = frame.copy(), settings.get("within") or []
            ascending = settings["best"] == "lowest"
            values = result[settings["column"]]
            ranked = (
                values.groupby([result[name] for name in within], dropna=False).rank(
                    method="min", ascending=ascending
                )
                if within
                else values.rank(method="min", ascending=ascending)
            )
            result[settings["name"].strip()] = ranked
            return {"out": result}
        case "share":
            result, within = frame.copy(), settings.get("within") or []
            values = result[settings["column"]]
            total = (
                values.groupby([result[name] for name in within], dropna=False).transform("sum")
                if within
                else pandas.Series(values.sum(), index=values.index)
            )
            result[settings["name"].strip()] = values / total.where(total != 0)
            return {"out": result}
        case "group_figure":
            result = frame.copy()
            values = result[settings["column"]]
            groups = [result[name] for name in settings["within"]]
            how = settings["how"]
            figure = values.groupby(groups, dropna=False).transform(
                how if how != "count" else "count"
            )
            result[settings["name"].strip()] = figure.astype("float64")
            return {"out": result}
        case "change":
            result = frame.copy()
            within = settings.get("within") or []
            ordered = result.sort_values(settings["order"], kind="stable", na_position="last")
            values = ordered[settings["column"]]
            grouped = (
                values.groupby([ordered[name] for name in within], dropna=False) if within else None
            )
            if settings["since"] == "previous":
                earlier = grouped.shift() if grouped is not None else values.shift()
            else:
                earlier = (
                    grouped.transform("first")
                    if grouped is not None
                    else pandas.Series(values.iloc[0] if len(values) else None, index=values.index)
                )
            if settings["how"] == "difference":
                change = values - earlier
            elif settings["how"] == "percent":
                change = (values - earlier) / earlier.abs().where(earlier != 0)
            else:
                change = earlier
            result[settings["name"].strip()] = change.reindex(result.index).astype("float64")
            return {"out": result}
        case "report_data":
            return context.report_data(settings)
    raise BlockError("This kind of block doesn't exist.")


def summarise(values, how: str):
    import pandas

    match how:
        case "count":
            return len(values)
        case "distinct":
            return values.nunique(dropna=True)
        case "first":
            present = values.dropna()
            return present.iloc[0] if len(present) else None
        case "last":
            present = values.dropna()
            return present.iloc[-1] if len(present) else None
        case "sum":
            return pandas.to_numeric(values, errors="coerce").sum(min_count=1)
        case "mean":
            return pandas.to_numeric(values, errors="coerce").mean()
        case "median":
            return pandas.to_numeric(values, errors="coerce").median()
        case "min":
            present = values.dropna()
            return present.min() if len(present) else None
        case "max":
            present = values.dropna()
            return present.max() if len(present) else None
    raise BlockError("Unknown figure")
