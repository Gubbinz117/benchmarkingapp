"""The building blocks a flow is made of.

Each block has a form (FIELDS), works out the columns it gives from the columns it gets
(`columns`), and does its work on pandas DataFrames (`run`). Column names only ever come from
the columns that reach a block, and values are never run as code. No Django here: this also
runs inside the locked-down flow process.
"""

import re

try:
    from .formula import (
        FLAG,
        NUMBER,
        TEXT,
        FormulaError,
        check,
        evaluate,
        matches,
        parse,
        round_half_up,
    )
except ImportError:  # in the flow process, which has this folder on its path instead
    from formula import (
        FLAG,
        NUMBER,
        TEXT,
        FormulaError,
        check,
        evaluate,
        matches,
        parse,
        round_half_up,
    )

MAX_ROWS = 1_000_000  # inside a flow; saved datasets have their own limit
MAX_LIST = 200  # items in one setting
TEXT_TESTS = ("contains", "not contains", "starts", "ends", "matches")
NO_VALUE = ("blank", "filled", "true", "false")
TESTS = {
    "=": "is",
    "!=": "isn't",
    ">": "is more than",
    ">=": "is at least",
    "<": "is less than",
    "<=": "is at most",
    "one of": "is one of (separate with ;)",
    "not one of": "isn't one of (separate with ;)",
    "between": "is between",
    "contains": "contains",
    "not contains": "doesn't contain",
    "starts": "starts with",
    "ends": "ends with",
    "matches": "matches a pattern (* is anything, ? one character)",
    "blank": "is blank",
    "filled": "isn't blank",
    "true": "is true",
    "false": "is false",
}
GROUP_FIGURES = ("median", "mean", "min", "max", "sum", "count", "std", "q1", "q3", "first", "last")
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
    "filled": "Count of values that aren't blank",
    "std": "Standard deviation",
    "var": "Variance",
    "q1": "Lower quartile (25%)",
    "q3": "Upper quartile (75%)",
    "mode": "Most common value",
    "join": "Every value, joined with commas",
}
NUMBER_HOWS = ("sum", "mean", "median", "std", "var", "q1", "q3")
COUNT_HOWS = ("count", "distinct", "filled")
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
                "choices": {"all": "every test", "any": "any test", "formula": "a formula"},
            },
            {
                "name": "conditions",
                "label": "Tests",
                "type": "conditions",
                "choices": TESTS,
                "when": ["match", "all", "any"],
            },
            {
                "name": "formula",
                "label": "Keep rows where",
                "type": "formula",
                "when": ["match", "formula"],
                "help": "A formula that gives true or false, such as value > family_median",
            },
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
        "fields": [
            {"name": "columns", "label": "Columns", "type": "columns", "optional": True},
            {
                "name": "keep",
                "label": "Keep",
                "type": "choice",
                "choices": {
                    "first": "the first of each",
                    "last": "the last of each",
                    "none": "only rows that aren't repeated at all",
                },
            },
        ],
    },
    "sort": {
        "group": "Rows",
        "label": "Sort",
        "help": "Put the rows in order.",
        "fields": [
            {"name": "sorts", "label": "Sort by", "type": "sorts"},
            {
                "name": "blanks",
                "label": "Blanks go",
                "type": "choice",
                "choices": {"last": "last", "first": "first"},
            },
        ],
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
                "choices": {
                    "keep": "Keep only these",
                    "remove": "Remove these",
                    "keep_type": "Keep only columns of a type",
                    "remove_type": "Remove columns of a type",
                    "keep_like": "Keep only columns whose names contain",
                    "remove_like": "Remove columns whose names contain",
                },
            },
            {
                "name": "columns",
                "label": "Columns",
                "type": "columns",
                "when": ["mode", "keep", "remove"],
            },
            {
                "name": "kind",
                "label": "Type",
                "type": "choice",
                "choices": {NUMBER: "Numbers", TEXT: "Text", FLAG: "True or false"},
                "when": ["mode", "keep_type", "remove_type"],
            },
            {
                "name": "pattern",
                "label": "Names containing (* is anything)",
                "type": "text",
                "when": ["mode", "keep_like", "remove_like"],
            },
        ],
    },
    "rename": {
        "group": "Columns",
        "label": "Rename",
        "help": "Give columns new names, one by one or several at once.",
        "fields": [
            {
                "name": "mode",
                "label": "",
                "type": "choice",
                "choices": {
                    "columns": "Choose new names",
                    "prefix": "Add text before the names",
                    "suffix": "Add text after the names",
                    "replace": "Replace text in the names",
                    "tidy": "Tidy names (lower case, _ for spaces)",
                    "upper": "Names in capitals",
                    "title": "Names With Capitals",
                },
            },
            {"name": "renames", "label": "Columns", "type": "renames", "when": ["mode", "columns"]},
            {"name": "text", "label": "Text", "type": "text", "when": ["mode", "prefix", "suffix"]},
            {"name": "find", "label": "Find", "type": "text", "when": ["mode", "replace"]},
            {
                "name": "put",
                "label": "Put instead",
                "type": "text",
                "optional": True,
                "when": ["mode", "replace"],
            },
            {
                "name": "only",
                "label": "Only these columns (or all of them)",
                "type": "columns",
                "optional": True,
                "when": ["mode", "prefix", "suffix", "replace", "tidy", "upper", "title"],
            },
        ],
    },
    "convert": {
        "group": "Columns",
        "label": "Change type",
        "help": (
            "Treat columns as numbers, text, true/false or dates. "
            "Values that can't be turned into numbers or dates become blank."
        ),
        "fields": [
            {"name": "columns", "label": "Columns", "type": "columns"},
            {
                "name": "to",
                "label": "To",
                "type": "choice",
                "choices": {
                    NUMBER: "Numbers",
                    TEXT: "Text",
                    FLAG: "True or false",
                    "date": "Dates, written as 2024-03-31",
                    "whole": "Whole numbers (rounded)",
                },
            },
        ],
    },
    "fill": {
        "group": "Columns",
        "label": "Fill blanks",
        "help": "Put something in the blank cells of columns.",
        "fields": [
            {"name": "columns", "label": "Columns", "type": "columns"},
            {
                "name": "method",
                "label": "With",
                "type": "choice",
                "choices": {
                    "value": "this value",
                    "above": "the value above",
                    "below": "the value below",
                    "between": "a value in between those above and below (numbers)",
                    "mean": "the mean (numbers)",
                    "median": "the median (numbers)",
                    "mode": "the most common value",
                },
            },
            {"name": "value", "label": "Value", "type": "text", "when": ["method", "value"]},
            {
                "name": "within",
                "label": "Only within groups of",
                "type": "columns",
                "optional": True,
                "when": ["method", "above", "below", "between", "mean", "median", "mode"],
            },
        ],
    },
    "split": {
        "group": "Columns",
        "label": "Split text",
        "help": "Split text at a separator: keep one part, or make a column or row of each.",
        "fields": [
            {"name": "column", "label": "Column", "type": "column", "kinds": [TEXT]},
            {"name": "separator", "label": "Split at", "type": "text"},
            {
                "name": "mode",
                "label": "Then",
                "type": "choice",
                "choices": {
                    "part": "keep one part",
                    "columns": "make a column of each part",
                    "rows": "make a row of each part",
                },
            },
            {
                "name": "part",
                "label": "Part (1 is the first, -1 the last)",
                "type": "number",
                "when": ["mode", "part"],
            },
            {
                "name": "count",
                "label": "Up to this many columns",
                "type": "number",
                "when": ["mode", "columns"],
            },
            {
                "name": "name",
                "label": "New column (or the start of their names)",
                "type": "text",
                "when": ["mode", "part", "columns"],
            },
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
                    "right": "every right row",
                    "outer": "every row from both sides",
                    "semi": "left rows that have a match (no right columns)",
                    "anti": "left rows that have no match (no right columns)",
                    "cross": "every left row with every right row",
                },
            },
            {
                "name": "pairs",
                "label": "Match",
                "type": "pairs",
                "when": ["how", "inner", "left", "right", "outer", "semi", "anti"],
            },
        ],
    },
    "append": {
        "group": "Combine",
        "label": "Append",
        "help": "Put tables one under the other. Columns are matched by name.",
        "inputs": "many",
        "fields": [
            {
                "name": "columns",
                "label": "Columns",
                "type": "choice",
                "choices": {
                    "all": "every column (blank where a table doesn't have it)",
                    "common": "only the columns every table has",
                },
            },
            {
                "name": "source",
                "label": "A column saying which table each row came from (optional)",
                "type": "text",
                "optional": True,
            },
        ],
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
                    key: HOWS[key]
                    for key in ("first", "last", "sum", "mean", "median", "min", "max", "count")
                },
            },
            {
                "name": "fill",
                "label": "Put this where there's nothing (optional)",
                "type": "text",
                "optional": True,
            },
        ],
    },
    "unpivot": {
        "group": "Summarise",
        "label": "Unpivot",
        "help": "Turn columns into rows: one row for each of the chosen columns.",
        "fields": [
            {
                "name": "mode",
                "label": "",
                "type": "choice",
                "choices": {
                    "these": "Turn these columns into rows",
                    "others": "Keep these columns, turn all the others into rows",
                },
            },
            {"name": "columns", "label": "Columns", "type": "columns"},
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
            {
                "name": "method",
                "label": "Equal values",
                "type": "choice",
                "choices": {
                    "min": "share the best rank (1, 2, 2, 4)",
                    "dense": "share a rank, with no gaps (1, 2, 2, 3)",
                    "first": "take turns, in the rows' order (1, 2, 3, 4)",
                    "average": "share the average rank (1, 2.5, 2.5, 4)",
                    "percent": "as a percentile instead (0 to 1, 1 the best)",
                },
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
                "choices": {key: HOWS[key] for key in GROUP_FIGURES},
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
    "fill": {"method": "value", "value": "", "columns": []},
    "split": {"separator": "-", "mode": "part", "part": 1, "count": 2},
    "join_text": {"separator": " "},
    "convert": {"to": NUMBER, "columns": []},
    "distinct": {"keep": "first"},
    "rename": {"mode": "columns", "renames": [{"column": "", "name": ""}]},
    "append": {"columns": "all", "source": ""},
    "join": {"how": "left", "pairs": [{"left": "", "right": ""}]},
    "group": {"measures": [{"column": "", "how": "mean", "name": ""}]},
    "pivot": {"how": "first", "fill": ""},
    "unpivot": {"mode": "these", "names_as": "column", "values_as": "value"},
    "rank": {"best": "highest", "method": "min", "name": "rank"},
    "change": {"since": "previous", "how": "difference", "name": "change"},
    "share": {"name": "share"},
    "group_figure": {"how": "median", "within": [], "name": "group_median"},
    "report_data": {"basis": "real", "years": 10},
    "sort": {"sorts": [{"column": "", "descending": False}], "blanks": "last"},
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


def formula_kind(source, columns: dict) -> str:
    if not isinstance(source, str) or not source.strip():
        raise BlockError("Fill in a formula.")
    try:
        return check(parse(source), columns)
    except FormulaError as problem:
        raise BlockError(str(problem)) from None


def check_test(line: dict, columns: dict) -> str:
    """Check one test from a list of tests. Returns its column."""
    name = column(line, "column", columns, "Column")
    test = choice(line, "test", TESTS, "a test")
    if test in ("true", "false") and columns[name] != FLAG:
        raise BlockError(f"{name} isn't true or false.")
    if test in TEXT_TESTS and columns[name] != TEXT:
        raise BlockError(f"{name} isn't text.")
    if test in NO_VALUE:
        return name
    values = [line.get("value", "")] + ([line.get("value2", "")] if test == "between" else [])
    for value in values:
        if not isinstance(value, str) or len(value) > 2000:
            raise BlockError("A test's value is too long.")
        if test == "between" and not value.strip():
            raise BlockError("Fill in both ends of between.")
        for part in value.split(";") if test in ("one of", "not one of") else [value]:
            if test not in ("=", "!=") or part.strip():
                typed(part.strip(), columns[name] if test not in TEXT_TESTS else TEXT)
    return name


def row_test(frame, line: dict, columns: dict):
    """Which rows pass one test, as a Series of True and False. Text is compared ignoring case."""
    series, test = frame[line["column"]], line["test"]
    value, kind_of = line.get("value", ""), columns[line["column"]]
    empty = series.isna() | (series.astype("object") == "")

    def each(check):
        return series.map(lambda item: bool(check(item))).astype(bool)

    def lowered(item):
        return str(item).lower() if item is not None and item == item else ""

    match test:
        case "blank":
            return empty.astype(bool)
        case "filled":
            return (~empty).astype(bool)
        case "true" | "false":
            want = test == "true"
            return each(lambda item: item is not None and item == item and bool(item) == want)
        case "contains" | "not contains":
            part = value.lower()
            found = each(lambda item: part in lowered(item))
            return found if test == "contains" else ~found
        case "starts":
            return each(lambda item: lowered(item).startswith(value.lower()))
        case "ends":
            return each(lambda item: lowered(item).endswith(value.lower()))
        case "matches":
            return each(lambda item: matches(lowered(item), value))
        case "one of" | "not one of":
            wanted = {typed(part.strip(), kind_of) for part in value.split(";")}
            if kind_of == TEXT:
                lower = {str(item).lower() for item in wanted}
                found = each(lambda item: isinstance(item, str) and item.lower() in lower)
            else:
                found = (series.isin(wanted) & ~empty).astype(bool)
            return found if test == "one of" else ~found
        case "between":
            low, high = (typed(item.strip(), kind_of) for item in (value, line["value2"]))
            if kind_of == TEXT:
                low, high = str(low).lower(), str(high).lower()
                return each(lambda item: isinstance(item, str) and low <= item.lower() <= high)
            return (series.ge(low) & series.le(high) & ~empty).astype(bool)
    if test in ("=", "!=") and not value.strip():
        return (empty if test == "=" else ~empty).astype(bool)
    wanted = typed(value.strip(), kind_of)
    if kind_of == TEXT and test in ("=", "!="):
        lower = wanted.lower()
        same = each(lambda item: isinstance(item, str) and item.lower() == lower)
        return same if test == "=" else ~same
    compare = {"=": series.eq, "!=": series.ne, ">": series.gt, ">=": series.ge,
               "<": series.lt, "<=": series.le}[test]  # fmt: skip
    result = compare(wanted)
    return (result & ~empty if test != "!=" else result).fillna(False).astype(bool)


JOINS = ("inner", "left", "right", "outer", "semi", "anti", "cross")
RANKS = ("min", "dense", "first", "average", "percent")
SELECT_MODES = ("keep", "remove", "keep_type", "remove_type", "keep_like", "remove_like")


def some_columns(settings: dict, columns: dict, label: str) -> list:
    """The chosen columns, also from flows saved when a block took only one."""
    if not settings.get("columns") and settings.get("column"):
        return [column(settings, "column", columns, label)]
    return column_list(settings, "columns", columns, label)


def selected_columns(settings: dict, columns: dict) -> list:
    mode = choice(settings, "mode", SELECT_MODES, "keep or remove")
    if mode in ("keep", "remove"):
        chosen = column_list(settings, "columns", columns, "Columns")
    elif mode in ("keep_type", "remove_type"):
        kind = choice(settings, "kind", (NUMBER, TEXT, FLAG), "a type")
        chosen = [name for name, found in columns.items() if found == kind]
    else:
        pattern = text(settings, "pattern", "Names containing").lower()
        wanted = pattern if "*" in pattern else f"*{pattern}*"
        chosen = [name for name in columns if matches(name.lower(), wanted)]
    if mode.startswith("keep"):
        return chosen if mode == "keep" else [name for name in columns if name in chosen]
    return [name for name in columns if name not in chosen]


def new_names(settings: dict, columns: dict) -> dict:
    """{old name: new name} for a Rename block."""
    mode = settings.get("mode", "columns")
    if mode == "columns":
        return {
            column(line, "column", columns, "Column"): new_name(line.get("name"), "New name")
            for line in items(settings, "renames", "Columns")
        }
    only = column_list(settings, "only", columns, "Columns", optional=True) or list(columns)
    if mode in ("prefix", "suffix"):
        words = settings.get("text", "")
        if not isinstance(words, str) or not words or len(words) > 100:
            raise BlockError("Fill in the text to add.")
        return {name: words + name if mode == "prefix" else name + words for name in only}
    if mode == "replace":
        find = text(settings, "find", "Find", limit=100)
        put = settings.get("put", "") if isinstance(settings.get("put", ""), str) else ""
        return {name: name.replace(find, put[:100]).strip() for name in only}
    if mode == "tidy":
        return {
            name: re.sub(r"_+", "_", re.sub(r"[^\w]+", "_", name.strip().lower())).strip("_")
            for name in only
        }
    if mode == "upper":
        return {name: name.upper() for name in only}
    if mode == "title":
        return {name: " ".join(word[:1].upper() + word[1:] for word in name.split(" "))
                for name in only}  # fmt: skip
    raise BlockError("Choose how to rename.")


def plan(kind: str, settings: dict, inputs: list[dict], known: dict) -> dict:
    """Check the settings and work out the columns each output gives.

    `inputs` are the columns reaching the block (name -> type), one dict per input.
    `known` has the tables and datasets that can be read, and columns from the last run for
    blocks whose columns depend on the data. Returns {output: columns, or None if unknown}.
    Raises BlockError.
    """
    if kind in transforms.BLOCKS:
        return transforms.plan(kind, settings, inputs, known)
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
            match = choice(settings, "match", ("all", "any", "formula"), "how tests combine")
            if match == "formula":
                if formula_kind(settings.get("formula"), columns) not in (FLAG, "blank"):
                    raise BlockError("The formula should give true or false, such as value > 10.")
            else:
                for line in items(settings, "conditions", "Tests"):
                    check_test(line, columns)
        case "top":
            choice(settings, "which", ("top", "bottom"), "highest or lowest")
            whole(settings, "count", "How many", 1, 100_000)
            column(settings, "column", columns, "Of", [NUMBER, TEXT])
            column_list(settings, "within", columns, "Groups", optional=True)
        case "distinct":
            column_list(settings, "columns", columns, "Columns", optional=True)
            choice(settings | {"keep": settings.get("keep", "first")}, "keep",
                   ("first", "last", "none"), "which to keep")  # fmt: skip
        case "sort":
            for line in items(settings, "sorts", "Sort by"):
                column(line, "column", columns, "Sort by")
            choice({"blanks": settings.get("blanks", "last")}, "blanks", ("first", "last"),
                   "where blanks go")  # fmt: skip
        case "select":
            out = {name: columns[name] for name in selected_columns(settings, columns)}
            if not out:
                raise BlockError("That leaves no columns.")
        case "rename":
            out = {}
            renames = new_names(settings, columns)
            for name, kind in columns.items():
                wanted = renames.get(name, name)
                if not wanted:
                    raise BlockError(f"{name} would have no name.")
                if wanted in out:
                    raise BlockError(f"Two columns would be called {wanted}.")
                out[wanted] = kind
        case "convert":
            to = choice(settings, "to", (NUMBER, TEXT, FLAG, "date", "whole"), "a type")
            for name in some_columns(settings, columns, "Columns"):
                out[name] = {"date": TEXT, "whole": NUMBER}.get(to, to)
        case "fill":
            names = some_columns(settings, columns, "Columns")
            methods = ("value", "above", "below", "between", "mean", "median", "mode")
            method = choice(settings, "method", methods, "what to fill with")
            if method == "value":
                value = text(settings, "value", "Value")
                for name in names:
                    typed(value, columns[name])
            else:
                column_list(settings, "within", columns, "Groups", optional=True)
            if method in ("between", "mean", "median"):
                if wrong := [name for name in names if columns[name] != NUMBER]:
                    raise BlockError(f"That needs numbers, and {wrong[0]} isn't.")
        case "split":
            name = column(settings, "column", columns, "Column", [TEXT])
            if not isinstance(settings.get("separator"), str) or not settings["separator"]:
                raise BlockError("Fill in where to split.")
            mode = settings.get("mode", "part")
            if mode == "part":
                part = whole(settings, "part", "Part", -100, 100)
                if part == 0:
                    raise BlockError("Part 1 is the first, -1 the last. There's no part 0.")
                out[new_name(settings.get("name"))] = TEXT
            elif mode == "columns":
                count = whole(settings, "count", "How many columns", 2, 50)
                start = new_name(settings.get("name"), "The start of the new columns' names")
                for number in range(1, count + 1):
                    out[f"{start}_{number}"] = TEXT
            elif mode == "rows":
                out[name] = TEXT
            else:
                raise BlockError("Choose what to do with the parts.")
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
            how = choice(settings, "how", JOINS, "which rows to keep")
            if how == "cross":
                out = dict(left)
                for name, kind in right.items():
                    out[name if name not in out else f"{name}_right"] = kind
                return {"out": out}
            pairs = items(settings, "pairs", "Match")
            for pair in pairs:
                a = column(pair, "left", left, "Left column")
                b = column(pair, "right", right, "Right column")
                if left[a] != right[b]:
                    raise BlockError(
                        f"{a} and {b} are different types. Change one with Change type."
                    )
            if how in ("semi", "anti"):
                return {"out": dict(left)}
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
            mode = settings.get("columns", "all")
            choice({"columns": mode}, "columns", ("all", "common"), "which columns")
            if mode == "common":
                out = {
                    name: kind for name, kind in out.items() if all(name in one for one in inputs)
                }
            if source := text(settings, "source", "Source column", optional=True, limit=100):
                if source in out:
                    raise BlockError(f"There's already a column called {source}.")
                out[source] = NUMBER
        case "group":
            by = column_list(settings, "by", columns, "Group by", optional=True)
            out = {name: columns[name] for name in by}
            for line in items(settings, "measures", "Figures"):
                how = choice(line, "how", HOWS, "a figure")
                if how != "count":
                    source = column(line, "column", columns, "Figure of")
                    if how in NUMBER_HOWS and columns[source] != NUMBER:
                        raise BlockError(f"{HOWS[how]} needs numbers, and {source} isn't.")
                name = new_name(
                    line.get("name") or f"{how}_{line.get('column', 'rows')}", "Figure name"
                )
                if name in out:
                    raise BlockError(f"Two columns would be called {name}.")
                kind_found = (
                    NUMBER
                    if how in NUMBER_HOWS + COUNT_HOWS
                    else TEXT
                    if how == "join"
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
                ("first", "last", "sum", "mean", "median", "min", "max", "count"),
                "what to do with more than one",
            )
            if how in NUMBER_HOWS and columns[values] != NUMBER:
                raise BlockError(f"{HOWS[how]} needs numbers.")
            if fill := text(settings, "fill", "Fill", optional=True):
                typed(fill, NUMBER if how == "count" else columns[values])
            return {"out": known.get("last", {}).get("out")}
        case "unpivot":
            chosen = column_list(settings, "columns", columns, "Columns")
            if settings.get("mode", "these") == "others":
                chosen = [name for name in columns if name not in chosen]
                if not chosen:
                    raise BlockError("There are no other columns to turn into rows.")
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
                choice({"method": settings.get("method", "min")}, "method", RANKS, "equal values")
            if kind == "group_figure":
                choice(settings, "how", GROUP_FIGURES, "a figure")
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
    if kind == "whole":
        numbers = pandas.to_numeric(series, errors="coerce").astype("float64")
        return numbers.map(lambda item: item if item != item else round_half_up(item, 0))
    if kind == "date":
        return evaluate(["call", "date", [["column", series.name, 0]], 0], series.to_frame())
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

    if kind in transforms.BLOCKS:
        return transforms.run(kind, settings, frames, context)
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
            if settings["match"] == "formula":
                keep = evaluate(parse(settings["formula"]), frame)
                keep = keep.map(
                    lambda item: bool(item) if item is not None and item == item else False
                )
                return {"out": frame[keep.values.astype(bool)].reset_index(drop=True)}
            tests = [row_test(frame, line, columns) for line in settings["conditions"]]
            if not tests:
                return {"out": frame}
            keep = tests[0]
            for test in tests[1:]:
                keep = (keep & test) if settings["match"] == "all" else (keep | test)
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
            keep = {"first": "first", "last": "last", "none": False}[settings.get("keep", "first")]
            return {"out": frame.drop_duplicates(chosen, keep=keep).reset_index(drop=True)}
        case "sort":
            names = [line["column"] for line in settings["sorts"]]
            ascending = [not line.get("descending") for line in settings["sorts"]]
            blanks = settings.get("blanks", "last")
            result = frame
            for name, up in reversed(list(zip(names, ascending, strict=True))):
                key = sort_key(result[name].reset_index(drop=True), columns[name])
                positions = key.sort_values(ascending=up, na_position=blanks, kind="stable").index
                result = result.iloc[positions]
            return {"out": result.reset_index(drop=True)}
        case "select":
            return {"out": frame[selected_columns(settings, columns)]}
        case "rename":
            return {"out": frame.rename(columns=new_names(settings, columns))}
        case "convert":
            result = frame.copy()
            for name in some_columns(settings, columns, "Columns"):
                result[name] = as_kind(result[name], settings["to"])
            return {"out": result}
        case "fill":
            result = frame.copy()
            for name in some_columns(settings, columns, "Columns"):
                result[name] = filled(result, name, columns[name], settings)
            return {"out": result}
        case "split":
            result, mode = frame.copy(), settings.get("mode", "part")
            source, separator = settings["column"], settings["separator"]
            if mode == "rows":
                parts = result[source].map(
                    lambda item: (
                        [part.strip() for part in item.split(separator)]
                        if isinstance(item, str)
                        else [None]
                    )
                )
                if parts.map(len).sum() > MAX_ROWS:
                    raise BlockError(f"That makes more than {MAX_ROWS:,} rows.")
                result[source] = parts
                result = result.explode(source, ignore_index=True)
                result[source] = result[source].astype("object")
                return {"out": result}
            if mode == "columns":
                count, start = int(settings["count"]), settings["name"].strip()
                for number in range(1, count + 1):
                    result[f"{start}_{number}"] = result[source].map(
                        lambda item, n=number: split_part(item, separator, n)
                    ).astype("object")  # fmt: skip
                return {"out": result}
            part = int(settings["part"])
            result[settings["name"].strip()] = (
                result[source].map(lambda item: split_part(item, separator, part)).astype("object")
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
            if settings["how"] == "cross":
                if len(left) * len(right) > MAX_ROWS:
                    raise BlockError(
                        f"That makes {len(left) * len(right):,} rows. "
                        f"A flow can handle {MAX_ROWS:,}."
                    )
                renamed = {name: f"{name}_right" for name in right.columns if name in left.columns}
                return {"out": left.merge(right.rename(columns=renamed), how="cross")}
            pairs = settings["pairs"]
            if settings["how"] in ("semi", "anti"):
                keys = right[[pair["right"] for pair in pairs]].drop_duplicates()
                keys.columns = [f"__key{n}" for n in range(len(pairs))]
                found = (
                    left.merge(
                        keys.assign(__found=True),
                        how="left",
                        left_on=[pair["left"] for pair in pairs],
                        right_on=list(keys.columns),
                    )["__found"]
                    .notna()
                    .values
                )
                keep = found if settings["how"] == "semi" else ~found
                return {"out": left[keep].reset_index(drop=True)}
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
            if settings["how"] in ("outer", "right"):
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
            join = "inner" if settings.get("columns") == "common" else "outer"
            if source := (settings.get("source") or "").strip():
                frames = [one.assign(**{source: number + 1}) for number, one in enumerate(frames)]
            return {"out": pandas.concat(frames, ignore_index=True, sort=False, join=join)}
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
            filler = (settings.get("fill") or "").strip()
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
            if filler:
                value = typed(filler, NUMBER if how == "count" else columns[settings["values"]])
                result = result.astype("object").where(result.notna(), value)
                result = result.infer_objects()
            return {"out": result.reset_index()}
        case "unpivot":
            chosen = settings["columns"]
            if settings.get("mode", "these") == "others":
                chosen = [name for name in frame.columns if name not in chosen]
            keep = [name for name in frame.columns if name not in chosen]
            result = frame.melt(
                id_vars=keep,
                value_vars=chosen,
                var_name=settings["names_as"].strip(),
                value_name=settings["values_as"].strip(),
            )
            return {"out": result}
        case "rank":
            result, within = frame.copy(), settings.get("within") or []
            method = settings.get("method", "min")
            # A percentile: 1 for the best, so lowest-is-best ranks high values low.
            ascending = (settings["best"] == "lowest") != (method == "percent")
            options = {"method": "average" if method == "percent" else method,
                       "ascending": ascending, "pct": method == "percent"}  # fmt: skip
            values = result[settings["column"]]
            ranked = (
                values.groupby([result[name] for name in within], dropna=False).rank(**options)
                if within
                else values.rank(**options)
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
            quartile = {"q1": 0.25, "q3": 0.75}.get(how)
            grouped = values.groupby(groups, dropna=False)
            figure = (
                grouped.transform(lambda part, q=quartile: part.quantile(q))
                if quartile
                else grouped.transform(how)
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
        case "filled":
            return int((values.notna() & (values.astype("object") != "")).sum())
        case "std" | "var":
            numbers = pandas.to_numeric(values, errors="coerce")
            return numbers.std() if how == "std" else numbers.var()
        case "q1" | "q3":
            numbers = pandas.to_numeric(values, errors="coerce")
            return numbers.quantile(0.25 if how == "q1" else 0.75)
        case "mode":
            present = values[values.notna() & (values.astype("object") != "")]
            if not len(present):
                return None
            counts = present.value_counts(sort=False)
            return counts.index[counts.to_numpy().argmax()]
        case "join":
            present = [as_text_value(item) for item in values if item is not None and item == item]
            return ", ".join(item for item in present if item)[:10_000]
    raise BlockError("Unknown figure")


def constant(value):
    """A function giving the same value for any row: a column of one value with .map()."""
    return lambda _item: value


def as_text_value(item) -> str:
    if isinstance(item, bool):
        return "true" if item else "false"
    if isinstance(item, float) and item.is_integer():
        return str(int(item))
    return str(item)


def split_part(item, separator: str, part: int):
    if not isinstance(item, str):
        return None
    parts = item.split(separator)
    index = part - 1 if part > 0 else part
    return parts[index].strip() if -len(parts) <= index < len(parts) else None


def sort_key(series, kind: str):
    """Text sorts ignoring case, as people expect; blanks are missing, so they go together."""
    if kind == TEXT:
        return series.map(lambda item: item.lower() if isinstance(item, str) and item else None)
    return series


def filled(frame, name: str, kind: str, settings: dict):
    """A column with its blanks filled as a Fill blanks block says."""
    series = frame[name]
    empty = series.isna() | (series.astype("object") == "")
    method = settings["method"]
    if method == "value":
        value = typed(settings["value"].strip(), kind)
        result = series.astype("object").where(~empty, value)
        return result.astype("float64") if kind == NUMBER else result
    cleaned = series.where(~empty)
    within = settings.get("within") or []
    grouped = cleaned.groupby([frame[item] for item in within], dropna=False) if within else None

    def each(work):
        return grouped.transform(work) if grouped is not None else work(cleaned)

    match method:
        case "above":
            return grouped.ffill() if grouped is not None else cleaned.ffill()
        case "below":
            return grouped.bfill() if grouped is not None else cleaned.bfill()
        case "between":
            return each(lambda part: part.interpolate(limit_area="inside"))
        case "mean" | "median":
            figure = (
                grouped.transform(method) if grouped is not None else getattr(cleaned, method)()
            )
            return cleaned.fillna(figure)
        case "mode":
            return cleaned.fillna(each(lambda part: part.map(constant(summarise(part, "mode")))))
    raise BlockError("Choose what to fill with.")


# The fuller set of blocks lives in transforms.py, which uses the helpers above.
try:
    from . import transforms
except ImportError:  # in the flow process
    import transforms

BLOCKS.update(transforms.BLOCKS)
DEFAULTS.update(transforms.DEFAULTS)
for spec in BLOCKS.values():
    spec.setdefault("inputs", 1)
    spec.setdefault("outputs", ["out"])
# The order the editor lists them in, by group.
PALETTE = [
    "read",
    "filter", "sort", "top", "slice", "sample", "distinct", "drop_blank",
    "select", "rename", "move", "convert", "fill", "replace", "clean_text", "split", "extract",
    "join_text", "date_parts",
    "quick", "conditional", "calculate", "bin", "cumulative", "rolling", "shift", "row_number",
    "row_figure", "scale",
    "join", "append",
    "group", "pivot", "unpivot", "count_values", "transpose", "profile", "correlate",
    "rank", "change", "share", "group_figure", "report_data",
    "save",
]  # fmt: skip
assert sorted(PALETTE) == sorted(BLOCKS), set(PALETTE) ^ set(BLOCKS)
BLOCKS = {kind: BLOCKS[kind] for kind in PALETTE}
NEEDS_LAST = ("pivot", "report_data", *transforms.NEEDS_LAST)
