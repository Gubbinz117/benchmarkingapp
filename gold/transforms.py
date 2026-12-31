"""More building blocks, for what people do with tables in pandas, Power Query or Alteryx.

Each block has a form (BLOCKS), a check that works out its columns (`plan`) and its work on
pandas DataFrames (`run`), as in blocks.py, which offers them with its own. Column names only
come from the columns that reach a block, values are never run as code, and patterns are
simple wildcards, never regular expressions people type. No Django here.
"""

import math
import re

try:
    from . import blocks as base
    from .formula import FLAG, NUMBER, TEXT, evaluate
except ImportError:  # in the flow process, which has this folder on its path instead
    import blocks as base
    from formula import FLAG, NUMBER, TEXT, evaluate

BlockError = base.BlockError
KINDS = {NUMBER: "Numbers", TEXT: "Text", FLAG: "True or false"}
GROUPS = {"name": "within", "label": "In each group of", "type": "columns", "optional": True}
ORDER = {"name": "order", "label": "In order of (or as the rows are)", "type": "column",
         "optional": True}  # fmt: skip
DOWN = {"name": "descending", "label": "Highest first", "type": "tick", "when": ["order", "*"]}


def new_column(default: str = "") -> dict:
    return {"name": "name", "label": "New column", "type": "text", "default": default}


QUICK = {
    "+": "plus",
    "-": "minus",
    "*": "times",
    "/": "divided by",
    "percent_of": "as a percentage of",
    "pct_change": "percentage change from",
    "difference": "difference from (always positive)",
    "min": "or the other, whichever is lower",
    "max": "or the other, whichever is higher",
    "power": "to the power of",
    "mod": "remainder after dividing by",
    "round": "rounded to this many decimal places",
}
RUNNING = {
    "sum": "Running total",
    "count": "Running count of rows",
    "mean": "Running mean",
    "min": "Lowest so far",
    "max": "Highest so far",
    "product": "Running product",
}
MOVING = {
    "mean": "Moving average",
    "sum": "Moving total",
    "median": "Moving median",
    "min": "Moving lowest",
    "max": "Moving highest",
    "std": "Moving standard deviation",
}
ACROSS = {
    "sum": "Sum",
    "mean": "Mean",
    "median": "Median",
    "min": "Lowest",
    "max": "Highest",
    "count": "How many aren't blank",
    "std": "Standard deviation",
    "which_max": "The name of the highest column",
    "which_min": "The name of the lowest column",
}
SCALES = {
    "zscore": "a standard score (how many standard deviations from the mean)",
    "robust": "distance from the median, in interquartile ranges",
    "minmax": "from 0 (the lowest) to 1 (the highest)",
    "percent_max": "a percentage of the highest",
    "index": "an index: 100 at a chosen row, such as the first year",
}
DATE_PARTS = {
    "date": "The date as 2024-03-31",
    "year": "Year",
    "quarter": "Quarter",
    "month": "Month number",
    "month_name": "Month name",
    "day": "Day of the month",
    "weekday": "Day of the week",
    "financial_year": "Financial year (from April)",
}
EXTRACT = {
    "first": "the first characters",
    "last": "the last characters",
    "from": "characters from a position",
    "word": "one word (1 is the first, -1 the last)",
    "between": "the text between two markers",
    "number": "the first number",
    "digits": "only the digits",
    "letters": "only the letters",
}

BLOCKS = {
    "slice": {
        "group": "Rows",
        "label": "Keep rows by position",
        "help": "Keep the first or last rows, a stretch of rows, or every so many.",
        "fields": [
            {"name": "which", "label": "Keep", "type": "choice", "choices": {
                "first": "the first rows", "last": "the last rows",
                "range": "rows from one place to another", "every": "every so many rows"}},
            {"name": "count", "label": "How many", "type": "number",
             "when": ["which", "first", "last", "every"]},
            {"name": "start", "label": "From row", "type": "number", "when": ["which", "range"]},
            {"name": "end", "label": "To row", "type": "number", "when": ["which", "range"]},
            {**GROUPS, "when": ["which", "first", "last"]},
        ],
    },
    "sample": {
        "group": "Rows",
        "label": "Random sample",
        "help": "Keep rows chosen at random. The same seed gives the same rows each time.",
        "fields": [
            {"name": "how", "label": "Keep", "type": "choice",
             "choices": {"count": "this many rows", "percent": "this percentage of the rows"}},
            {"name": "count", "label": "How many", "type": "number", "when": ["how", "count"]},
            {"name": "percent", "label": "Percentage", "type": "number",
             "when": ["how", "percent"]},
            {"name": "seed", "label": "Seed (change it for other rows)", "type": "number"},
            GROUPS,
        ],
    },
    "drop_blank": {
        "group": "Rows",
        "label": "Remove rows with blanks",
        "help": "Remove rows with blank cells in the chosen columns, or in any column.",
        "fields": [
            {"name": "columns", "label": "Columns (or every column)", "type": "columns",
             "optional": True},
            {"name": "how", "label": "Remove rows with", "type": "choice",
             "choices": {"any": "a blank in any of them", "all": "blanks in all of them"}},
        ],
    },
    "move": {
        "group": "Columns",
        "label": "Reorder columns",
        "help": "Move columns to the start, the end or after another, or sort them A to Z.",
        "fields": [
            {"name": "mode", "label": "", "type": "choice", "choices": {
                "start": "Move these to the start", "end": "Move these to the end",
                "after": "Move these after a column", "alphabetical": "Put every column A to Z"}},
            {"name": "columns", "label": "Columns", "type": "columns",
             "when": ["mode", "start", "end", "after"]},
            {"name": "anchor", "label": "After", "type": "column", "when": ["mode", "after"]},
        ],
    },
    "replace": {
        "group": "Columns",
        "label": "Replace values",
        "help": "Change values to others, such as N/A to blank, or words inside text.",
        "fields": [
            {"name": "columns", "label": "Columns", "type": "columns"},
            {"name": "mode", "label": "Replace", "type": "choice", "choices": {
                "whole": "whole values", "part": "text inside values"}},
            {"name": "replacements", "label": "Replacements", "type": "replacements",
             "help": "Leave Find empty to fill blanks, or Replace with empty to make cells blank."},
            {"name": "match_case", "label": "Match capitals exactly", "type": "tick"},
        ],
    },
    "clean_text": {
        "group": "Columns",
        "label": "Tidy text",
        "help": "Trim spaces, change capitals and take out characters, in text columns.",
        "fields": [
            {"name": "columns", "label": "Columns", "type": "columns", "kinds": [TEXT]},
            {"name": "trim", "label": "Remove spaces at the ends", "type": "tick"},
            {"name": "spaces", "label": "Make runs of spaces one space", "type": "tick"},
            {"name": "case", "label": "Capitals", "type": "choice", "choices": {
                "": "leave them as they are", "lower": "lower case", "upper": "UPPER CASE",
                "title": "Title Case", "sentence": "Sentence case"}},
            {"name": "punctuation", "label": "Remove punctuation", "type": "tick"},
            {"name": "digits", "label": "Remove digits", "type": "tick"},
            {"name": "empty", "label": "Make empty text blank", "type": "tick"},
        ],
    },
    "extract": {
        "group": "Columns",
        "label": "Take part of the text",
        "help": "A new column with part of a text column, such as its first 4 characters.",
        "fields": [
            {"name": "column", "label": "From", "type": "column", "kinds": [TEXT]},
            {"name": "what", "label": "Take", "type": "choice", "choices": EXTRACT},
            {"name": "count", "label": "How many", "type": "number",
             "when": ["what", "first", "last", "from"]},
            {"name": "start", "label": "From character", "type": "number",
             "when": ["what", "from"]},
            {"name": "word", "label": "Word", "type": "number", "when": ["what", "word"]},
            {"name": "after", "label": "After", "type": "text", "optional": True,
             "when": ["what", "between"]},
            {"name": "before", "label": "Before", "type": "text", "optional": True,
             "when": ["what", "between"]},
            new_column(),
        ],
    },
    "date_parts": {
        "group": "Columns",
        "label": "Date parts",
        "help": "New columns with the year, month, financial year and so on of a date.",
        "fields": [
            {"name": "column", "label": "Date", "type": "column"},
            {"name": "parts", "label": "Parts", "type": "options", "choices": DATE_PARTS},
        ],
    },
    "quick": {
        "group": "Calculate",
        "label": "Quick calculation",
        "help": "A new column from two numbers, chosen from lists: no formula to write.",
        "fields": [
            {"name": "a", "label": "Take", "type": "column", "kinds": [NUMBER]},
            {"name": "op", "label": "", "type": "choice", "choices": QUICK},
            {"name": "b_kind", "label": "And", "type": "choice",
             "choices": {"column": "a column", "value": "a number"}},
            {"name": "b_column", "label": "Column", "type": "column", "kinds": [NUMBER],
             "when": ["b_kind", "column"]},
            {"name": "b_value", "label": "Number", "type": "number", "when": ["b_kind", "value"]},
            new_column(),
        ],
    },
    "conditional": {
        "group": "Calculate",
        "label": "Conditional column",
        "help": "A new column whose value depends on tests: the first that passes decides.",
        "fields": [
            {"name": "rules", "label": "If", "type": "rules", "choices": base.TESTS},
            {"name": "otherwise_kind", "label": "Otherwise", "type": "choice",
             "choices": {"value": "this value", "column": "the value of a column"}},
            {"name": "otherwise", "label": "Value (or leave blank)", "type": "text",
             "optional": True, "when": ["otherwise_kind", "value"]},
            {"name": "otherwise_column", "label": "Column", "type": "column",
             "when": ["otherwise_kind", "column"]},
            new_column(),
        ],
    },
    "bin": {
        "group": "Calculate",
        "label": "Group numbers into bands",
        "help": "Put numbers into bands, such as quartiles, ranges of equal width or your own.",
        "fields": [
            {"name": "column", "label": "Numbers in", "type": "column", "kinds": [NUMBER]},
            {"name": "method", "label": "Bands", "type": "choice", "choices": {
                "quantile": "groups with the same number of rows (quartiles, deciles...)",
                "equal": "ranges of equal width",
                "edges": "my own bands"}},
            {"name": "count", "label": "How many bands", "type": "number",
             "when": ["method", "quantile", "equal"]},
            {"name": "bands", "label": "Bands", "type": "bins", "when": ["method", "edges"]},
            {"name": "labels", "label": "Call each band", "type": "choice", "choices": {
                "number": "by its number (1 is the lowest)", "range": "by its range (10 to 20)"},
             "when": ["method", "quantile", "equal"]},
            {**GROUPS, "when": ["method", "quantile"]},
            new_column(),
        ],
    },
    "cumulative": {
        "group": "Calculate",
        "label": "Running total",
        "help": "A running total, count, mean, lowest or highest, row by row.",
        "fields": [
            {"name": "how", "label": "Figure", "type": "choice", "choices": RUNNING},
            {"name": "column", "label": "Of", "type": "column", "kinds": [NUMBER],
             "when": ["how", "sum", "mean", "min", "max", "product"]},
            ORDER, DOWN, GROUPS, new_column(),
        ],
    },
    "rolling": {
        "group": "Calculate",
        "label": "Moving figure",
        "help": "A figure over the last few rows, such as a 3-year moving average.",
        "fields": [
            {"name": "how", "label": "Figure", "type": "choice", "choices": MOVING},
            {"name": "column", "label": "Of", "type": "column", "kinds": [NUMBER]},
            {"name": "size", "label": "Over this many rows, with this one", "type": "number"},
            {"name": "complete", "label": "Only where there are that many rows", "type": "tick"},
            ORDER, DOWN, GROUPS, new_column(),
        ],
    },
    "shift": {
        "group": "Calculate",
        "label": "Value from another row",
        "help": "The value from a row before or after, such as last year's figure.",
        "fields": [
            {"name": "column", "label": "Value of", "type": "column"},
            {"name": "steps", "label": "How many rows", "type": "number"},
            {"name": "direction", "label": "", "type": "choice",
             "choices": {"previous": "before this one", "next": "after this one"}},
            ORDER, DOWN, GROUPS, new_column(),
        ],
    },
    "row_number": {
        "group": "Calculate",
        "label": "Number the rows",
        "help": "Number the rows 1, 2, 3, in each group if you choose.",
        "fields": [
            ORDER, DOWN, GROUPS,
            {"name": "start", "label": "Start at", "type": "number"},
            new_column(),
        ],
    },
    "row_figure": {
        "group": "Calculate",
        "label": "Figure across columns",
        "help": "For each row, a figure from several of its columns, such as their total.",
        "fields": [
            {"name": "how", "label": "Figure", "type": "choice", "choices": ACROSS},
            {"name": "columns", "label": "Of", "type": "columns", "kinds": [NUMBER]},
            new_column(),
        ],
    },
    "scale": {
        "group": "Calculate",
        "label": "Rescale",
        "help": "Put values on a common scale, to compare things measured differently.",
        "fields": [
            {"name": "column", "label": "Value", "type": "column", "kinds": [NUMBER]},
            {"name": "how", "label": "As", "type": "choice", "choices": SCALES},
            {"name": "base_column", "label": "100 where", "type": "column",
             "when": ["how", "index"]},
            {"name": "base_value", "label": "is", "type": "value", "of": "base_column",
             "when": ["how", "index"]},
            GROUPS, new_column(),
        ],
    },
    "count_values": {
        "group": "Summarise",
        "label": "Count each value",
        "help": "How many rows have each value, or each combination of values.",
        "fields": [
            {"name": "columns", "label": "Of", "type": "columns"},
            {"name": "share", "label": "Add each one's share of the rows", "type": "tick"},
            {"name": "blanks", "label": "Count blanks too", "type": "tick"},
            {**new_column(), "label": "Count column"},
        ],
    },
    "transpose": {
        "group": "Summarise",
        "label": "Swap rows and columns",
        "help": "Turn the table on its side: each column becomes a row. Up to 500 rows.",
        "fields": [
            {"name": "header", "label": "New columns' names from (optional)", "type": "column",
             "optional": True},
            {"name": "name", "label": "Column for the old column names", "type": "text"},
        ],
    },
    "profile": {
        "group": "Summarise",
        "label": "Describe the columns",
        "help": "A row for each column: its type, blanks, different values, lowest, highest...",
        "fields": [{"name": "columns", "label": "Columns (or every column)", "type": "columns",
                    "optional": True}],
    },
    "correlate": {
        "group": "Summarise",
        "label": "Correlation",
        "help": "How closely numbers in columns move together, from -1 to 1, for each pair.",
        "fields": [
            {"name": "columns", "label": "Columns", "type": "columns", "kinds": [NUMBER]},
            {"name": "method", "label": "Measure", "type": "choice", "choices": {
                "pearson": "in a straight line (Pearson)", "spearman": "in rank order (Spearman)"}},
        ],
    },
}  # fmt: skip

DEFAULTS = {
    "slice": {"which": "first", "count": 10, "start": 1, "end": 10},
    "sample": {"how": "count", "count": 100, "percent": 10, "seed": 1},
    "drop_blank": {"columns": [], "how": "any"},
    "move": {"mode": "start", "columns": []},
    "replace": {"columns": [], "mode": "whole", "replacements": [{"find": "", "put": ""}],
                "match_case": False},
    "clean_text": {"columns": [], "trim": True, "spaces": True, "case": "", "punctuation": False,
                   "digits": False, "empty": True},
    "extract": {"what": "first", "count": 4, "start": 1, "word": 1, "after": "", "before": "",
                "name": "part"},
    "date_parts": {"parts": ["year", "month_name", "financial_year"]},
    "quick": {"op": "-", "b_kind": "column", "b_value": 0, "name": "result"},
    "conditional": {"rules": [{"column": "", "test": ">", "value": "", "then_kind": "value",
                               "then": ""}],
                    "otherwise_kind": "value", "otherwise": "", "name": "group"},
    "bin": {"method": "quantile", "count": 4, "labels": "number",
            "bands": [{"up_to": "", "label": ""}], "name": "band"},
    "cumulative": {"how": "sum", "name": "running_total"},
    "rolling": {"how": "mean", "size": 3, "complete": True, "name": "moving_average"},
    "shift": {"steps": 1, "direction": "previous", "name": "previous"},
    "row_number": {"start": 1, "name": "row"},
    "row_figure": {"how": "sum", "columns": [], "name": "total"},
    "scale": {"how": "zscore", "name": "scaled"},
    "count_values": {"columns": [], "share": True, "blanks": False, "name": "count"},
    "transpose": {"name": "column"},
    "profile": {"columns": []},
    "correlate": {"columns": [], "method": "pearson"},
}  # fmt: skip
NEEDS_LAST = ("transpose",)  # columns depend on the data, as Pivot's do


def tick(settings: dict, name: str) -> bool:
    return settings.get(name) is True


def number(settings: dict, name: str, label: str) -> float:
    value = settings.get(name)
    if isinstance(value, str):
        try:
            value = float(value.replace(",", "").strip())
        except ValueError:
            pass
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
        raise BlockError(f"{label} should be a number.")
    return float(value)


def plan(kind: str, settings: dict, inputs: list[dict], known: dict) -> dict:
    columns = inputs[0] if inputs else {}
    out = dict(columns)
    choice, column, columns_of = base.choice, base.column, base.column_list
    match kind:
        case "slice":
            which = choice(settings, "which", ("first", "last", "range", "every"), "which rows")
            if which == "range":
                start = base.whole(settings, "start", "From row", 1, base.MAX_ROWS)
                if base.whole(settings, "end", "To row", 1, base.MAX_ROWS) < start:
                    raise BlockError("To row should come after From row.")
            else:
                base.whole(settings, "count", "How many", 1, base.MAX_ROWS)
            columns_of(settings, "within", columns, "Groups", optional=True)
        case "sample":
            if choice(settings, "how", ("count", "percent"), "how many") == "count":
                base.whole(settings, "count", "How many", 1, base.MAX_ROWS)
            elif not 0 < number(settings, "percent", "Percentage") <= 100:
                raise BlockError("The percentage should be more than 0 and at most 100.")
            base.whole(settings, "seed", "Seed", 0, 2**31)
            columns_of(settings, "within", columns, "Groups", optional=True)
        case "drop_blank":
            columns_of(settings, "columns", columns, "Columns", optional=True)
            choice(settings, "how", ("any", "all"), "which rows")
        case "move":
            out = {name: columns[name] for name in moved(settings, columns)}
        case "replace":
            names = columns_of(settings, "columns", columns, "Columns")
            mode = choice(settings, "mode", ("whole", "part"), "what to replace")
            pairs = base.items(settings, "replacements", "Replacements")
            for pair in pairs:
                find, put = (pair.get(key, "") for key in ("find", "put"))
                if not isinstance(find, str) or not isinstance(put, str):
                    raise BlockError("A replacement couldn't be read.")
                if len(find) > 500 or len(put) > 500:
                    raise BlockError("A replacement is too long.")
                for name in names:
                    if mode == "part" and columns[name] != TEXT:
                        raise BlockError(f"Replacing text inside values needs text: {name} isn't.")
                    if mode == "part" and not find:
                        raise BlockError("Fill in the text to find.")
                    for value in (find, put):
                        if mode == "whole" and value.strip():
                            base.typed(value.strip(), columns[name])
        case "clean_text":
            columns_of(settings, "columns", columns, "Columns")
            for name in settings["columns"]:
                if columns[name] != TEXT:
                    raise BlockError(f"{name} isn't text. Change its type first.")
            choice(settings, "case", ("", "lower", "upper", "title", "sentence"), "capitals")
        case "extract":
            column(settings, "column", columns, "The column to take from", [TEXT])
            what = choice(settings, "what", EXTRACT, "what to take")
            if what in ("first", "last", "from"):
                base.whole(settings, "count", "How many", 1, 100_000)
            if what == "from":
                base.whole(settings, "start", "From character", 1, 100_000)
            if what == "word" and base.whole(settings, "word", "Word", -100, 100) == 0:
                raise BlockError("Word 1 is the first, -1 the last. There's no word 0.")
            if what == "between":
                for key in ("after", "before"):
                    base.text(settings, key, key.title(), optional=True)
            out[base.new_name(settings.get("name"))] = NUMBER if what == "number" else TEXT
        case "date_parts":
            name = column(settings, "column", columns, "The date column")
            parts = settings.get("parts") or []
            if not isinstance(parts, list) or not parts or any(p not in DATE_PARTS for p in parts):
                raise BlockError("Choose at least one part.")
            for part in parts:
                numeric = part in ("year", "quarter", "month", "day")
                out[f"{name}_{part}"] = NUMBER if numeric else TEXT
        case "quick":
            column(settings, "a", columns, "The first number", [NUMBER])
            choice(settings, "op", QUICK, "a calculation")
            if choice(settings, "b_kind", ("column", "value"), "a column or a number") == "column":
                column(settings, "b_column", columns, "The second number", [NUMBER])
            else:
                number(settings, "b_value", "The number")
            out[base.new_name(settings.get("name"))] = NUMBER
        case "conditional":
            out[base.new_name(settings.get("name"))] = conditional_kind(settings, columns)
        case "bin":
            column(settings, "column", columns, "The column of numbers", [NUMBER])
            method = choice(settings, "method", ("quantile", "equal", "edges"), "the bands")
            if method == "edges":
                bands(settings)
                kind_found = TEXT
            else:
                base.whole(settings, "count", "How many bands", 2, 100)
                labels = choice(settings, "labels", ("number", "range"), "the bands' names")
                kind_found = NUMBER if labels == "number" else TEXT
                columns_of(settings, "within", columns, "Groups", optional=True)
            out[base.new_name(settings.get("name"))] = kind_found
        case "cumulative" | "rolling" | "shift" | "row_number":
            if kind == "cumulative" and choice(settings, "how", RUNNING, "a figure") != "count":
                column(settings, "column", columns, "The column", [NUMBER])
            if kind == "rolling":
                choice(settings, "how", MOVING, "a figure")
                column(settings, "column", columns, "The column", [NUMBER])
                base.whole(settings, "size", "How many rows", 1, 1000)
            if kind == "shift":
                column(settings, "column", columns, "The column")
                base.whole(settings, "steps", "How many rows", 1, 1000)
                choice(settings, "direction", ("previous", "next"), "before or after")
            if kind == "row_number":
                base.whole(settings, "start", "Start at", -1_000_000, 1_000_000)
            if settings.get("order"):
                column(settings, "order", columns, "In order of")
            columns_of(settings, "within", columns, "Groups", optional=True)
            made = columns[settings["column"]] if kind == "shift" else NUMBER
            out[base.new_name(settings.get("name"))] = made
        case "row_figure":
            how = choice(settings, "how", ACROSS, "a figure")
            columns_of(settings, "columns", columns, "Columns")
            for name in settings["columns"]:
                if columns[name] != NUMBER:
                    raise BlockError(f"{name} isn't numbers.")
            out[base.new_name(settings.get("name"))] = TEXT if how.startswith("which") else NUMBER
        case "scale":
            column(settings, "column", columns, "The column", [NUMBER])
            if choice(settings, "how", SCALES, "a scale") == "index":
                name = column(settings, "base_column", columns, "The column for 100")
                value = base.text(settings, "base_value", "The base value")
                base.typed(value, columns[name])
            columns_of(settings, "within", columns, "Groups", optional=True)
            out[base.new_name(settings.get("name"))] = NUMBER
        case "count_values":
            names = columns_of(settings, "columns", columns, "Columns")
            out = {name: columns[name] for name in names}
            count = base.new_name(settings.get("name"), "Count column")
            if count in out or (tick(settings, "share") and "share" in out | {count: 0}):
                raise BlockError("Choose new names for the count and share columns.")
            out[count] = NUMBER
            if tick(settings, "share"):
                out["share"] = NUMBER
        case "transpose":
            if settings.get("header"):
                column(settings, "header", columns, "New columns' names from")
            base.new_name(settings.get("name"), "Column for the old names")
            return {"out": known.get("last", {}).get("out")}
        case "profile":
            columns_of(settings, "columns", columns, "Columns", optional=True)
            out = {name: TEXT for name in ("column", "type")}
            out |= {name: NUMBER for name in ("rows", "blanks", "different", "lowest",
                                              "highest", "mean", "median", "std")}  # fmt: skip
            out |= {"most_common": TEXT, "example": TEXT}
        case "correlate":
            names = columns_of(settings, "columns", columns, "Columns")
            if len(names) < 2:
                raise BlockError("Choose at least two columns.")
            for name in names:
                if columns[name] != NUMBER:
                    raise BlockError(f"{name} isn't numbers.")
            choice(settings, "method", ("pearson", "spearman"), "a measure")
            out = {"column": TEXT, "other_column": TEXT, "correlation": NUMBER, "rows": NUMBER}
        case _:
            raise BlockError("This kind of block doesn't exist.")
    return {"out": out}


def moved(settings: dict, columns: dict) -> list:
    mode = base.choice(settings, "mode", ("start", "end", "after", "alphabetical"), "where to")
    if mode == "alphabetical":
        return sorted(columns, key=str.lower)
    chosen = base.column_list(settings, "columns", columns, "Columns")
    others = [name for name in columns if name not in chosen]
    if mode == "start":
        return chosen + others
    if mode == "end":
        return others + chosen
    anchor = base.column(settings, "anchor", columns, "After")
    if anchor in chosen:
        raise BlockError("Move them after a column that isn't being moved.")
    place = others.index(anchor) + 1
    return others[:place] + chosen + others[place:]


def result_kind(value: str) -> str:
    try:
        base.typed(value, NUMBER)
        return NUMBER
    except BlockError:
        return TEXT


def conditional_kind(settings: dict, columns: dict) -> str:
    """The type a Conditional column gives: numbers if every result is a number."""
    found = []
    for rule in base.items(settings, "rules", "Tests"):
        base.check_test(rule, columns)
        if rule.get("then_kind", "value") == "column":
            found.append(columns[base.column(rule, "then_column", columns, "Then the column")])
        else:
            value = rule.get("then", "")
            if not isinstance(value, str) or len(value) > 500:
                raise BlockError("A result is too long.")
            if value.strip():
                found.append(result_kind(value.strip()))
    if settings.get("otherwise_kind", "value") == "column":
        found.append(columns[base.column(settings, "otherwise_column", columns, "Otherwise")])
    elif otherwise := base.text(settings, "otherwise", "Otherwise", optional=True, limit=500):
        found.append(result_kind(otherwise))
    kinds = set(found)
    return kinds.pop() if len(kinds) == 1 else TEXT


def bands(settings: dict) -> list[tuple]:
    """[(up to, label)] in order; the last may be up to None, for anything higher."""
    found = []
    for band in base.items(settings, "bands", "Bands"):
        up_to, label = band.get("up_to", ""), band.get("label", "")
        if not isinstance(label, str) or len(label) > 200:
            raise BlockError("A band's name is too long.")
        if up_to in ("", None):
            found.append((None, label.strip()))
            continue
        found.append((number(band, "up_to", "Up to"), label.strip()))
    edges = [up_to for up_to, _ in found]
    if None in edges[:-1]:
        raise BlockError("Only the last band can be 'anything higher' (no Up to).")
    numbers = [edge for edge in edges if edge is not None]
    if numbers != sorted(numbers) or len(set(numbers)) < len(numbers):
        raise BlockError("Put the bands in order, lowest first, each higher than the last.")
    return found


def show(value: float) -> str:
    return f"{float(f'{value:.4g}'):,g}"


def ordered(frame, settings: dict, columns: dict):
    """(rows in the chosen order, groups in that order or None)."""
    result = frame.reset_index(drop=True)
    if settings.get("order"):
        key = base.sort_key(result[settings["order"]], columns[settings["order"]])
        positions = key.sort_values(
            ascending=not tick(settings, "descending"), na_position="last", kind="stable"
        ).index
        result = result.iloc[positions]
    within = settings.get("within") or []
    return result, [result[name] for name in within] or None


def run(kind: str, settings: dict, frames: list, context) -> dict:
    import numpy
    import pandas

    frame = frames[0] if frames else None
    columns = base.kinds_of(frame) if frame is not None else {}
    match kind:
        case "slice":
            which, within = settings["which"], settings.get("within") or []
            if which == "range":
                return {"out": frame.iloc[int(settings["start"]) - 1 : int(settings["end"])]
                        .reset_index(drop=True)}  # fmt: skip
            count = int(settings["count"])
            if which == "every":
                return {"out": frame.iloc[::count].reset_index(drop=True)}
            if within:
                grouped = frame.groupby(within, sort=False, dropna=False)
                kept = grouped.head(count) if which == "first" else grouped.tail(count)
            else:
                kept = frame.head(count) if which == "first" else frame.tail(count)
            return {"out": kept.reset_index(drop=True)}
        case "sample":
            seed, within = int(settings["seed"]), settings.get("within") or []

            def pick(part):
                if settings["how"] == "count":
                    return part.sample(n=min(int(settings["count"]), len(part)), random_state=seed)
                return part.sample(frac=float(settings["percent"]) / 100, random_state=seed)

            if within:
                chosen = [pick(part) for _, part in frame.groupby(within, sort=False, dropna=False)]
                kept = pandas.concat(chosen) if chosen else frame.iloc[:0]
            else:
                kept = pick(frame)
            return {"out": kept.sort_index().reset_index(drop=True)}
        case "drop_blank":
            names = settings.get("columns") or list(frame.columns)
            empty = pandas.DataFrame({name: blank(frame[name]) for name in names})
            drop = empty.any(axis=1) if settings["how"] == "any" else empty.all(axis=1)
            return {"out": frame[~drop.values].reset_index(drop=True)}
        case "move":
            return {"out": frame[moved(settings, columns)]}
        case "replace":
            result = frame.copy()
            for name in settings["columns"]:
                result[name] = replaced(result[name], columns[name], settings)
            return {"out": result}
        case "clean_text":
            result = frame.copy()
            for name in settings["columns"]:
                result[name] = result[name].map(lambda item: tidy(item, settings)).astype("object")
            return {"out": result}
        case "extract":
            result = frame.copy()
            result[settings["name"].strip()] = extracted(frame, settings).values
            return {"out": result}
        case "date_parts":
            result, source = frame.copy(), settings["column"]
            for part in settings["parts"]:
                tree = ["call", part, [["column", source, 0]], 0]
                result[f"{source}_{part}"] = evaluate(tree, frame).values
            return {"out": result}
        case "quick":
            result = frame.copy()
            a = pandas.to_numeric(frame[settings["a"]], errors="coerce").astype("float64")
            if settings["b_kind"] == "column":
                b = pandas.to_numeric(frame[settings["b_column"]], errors="coerce")
            else:
                b = pandas.Series(float(settings["b_value"]), index=frame.index)
            result[settings["name"].strip()] = quick(a, b.astype("float64"), settings["op"]).values
            return {"out": result}
        case "conditional":
            result = frame.copy()
            result[settings["name"].strip()] = conditional(frame, settings, columns).values
            return {"out": result}
        case "bin":
            result = frame.copy()
            result[settings["name"].strip()] = binned(frame, settings).values
            return {"out": result}
        case "cumulative" | "rolling" | "shift" | "row_number":
            rows, groups = ordered(frame, settings, columns)
            made = row_wise(kind, rows, groups, settings)
            result = frame.reset_index(drop=True).copy()
            result[settings["name"].strip()] = made.sort_index().values
            return {"out": result}
        case "row_figure":
            table = frame[settings["columns"]].apply(pandas.to_numeric, errors="coerce")
            result = frame.copy()
            result[settings["name"].strip()] = across(table, settings["how"]).values
            return {"out": result}
        case "scale":
            result = frame.copy()
            result[settings["name"].strip()] = scaled(frame, settings, columns).values
            return {"out": result}
        case "count_values":
            names, count = settings["columns"], settings["name"].strip()
            table = frame[names].copy()
            for name in names:
                table[name] = table[name].where(~blank(table[name]))
            counted = (
                table.groupby(names, dropna=not tick(settings, "blanks"), sort=True)
                .size()
                .reset_index(name=count)
                .sort_values(count, ascending=False, kind="stable")
                .reset_index(drop=True)
            )
            counted[count] = counted[count].astype("float64")
            if tick(settings, "share"):
                total = counted[count].sum()
                counted["share"] = counted[count] / total if total else numpy.nan
            return {"out": counted}
        case "transpose":
            if len(frame) > 500:
                raise BlockError(f"This table has {len(frame):,} rows. Swap up to 500.")
            header, holder = settings.get("header"), settings["name"].strip()
            body = frame.drop(columns=[header]) if header else frame
            names = (
                [base.as_text_value(item) if item == item and item is not None else ""
                 for item in frame[header]]
                if header
                else [str(number + 1) for number in range(len(frame))]
            )  # fmt: skip
            names = unique_names(names, reserved={holder})
            turned = pandas.DataFrame(body.to_numpy().T.tolist(), columns=names)
            turned.insert(0, holder, [str(name) for name in body.columns])
            return {"out": turned.infer_objects()}
        case "profile":
            names = settings.get("columns") or list(frame.columns)
            return {"out": pandas.DataFrame([profile(frame[name], name, columns[name])
                                             for name in names])}  # fmt: skip
        case "correlate":
            table = frame[settings["columns"]].apply(pandas.to_numeric, errors="coerce")
            found = table.corr(method=settings["method"])
            pairs = table.notna().astype(int)
            together = pairs.T @ pairs
            rows = []
            for n, first in enumerate(settings["columns"]):
                for second in settings["columns"][n + 1 :]:
                    value = found.loc[first, second]
                    rows.append({"column": first, "other_column": second,
                                 "correlation": None if value != value else float(value),
                                 "rows": float(together.loc[first, second])})  # fmt: skip
            result = pandas.DataFrame(
                rows, columns=["column", "other_column", "correlation", "rows"]
            )
            return {"out": result.astype({"correlation": "float64", "rows": "float64"})}
    raise BlockError("This kind of block doesn't exist.")


def blank(series):
    return series.isna() | (series.astype("object") == "")


def unique_names(names: list[str], reserved=()) -> list[str]:
    seen, result = set(reserved), []
    for name in names:
        candidate, number = name or "blank", 1
        while candidate in seen:
            number += 1
            candidate = f"{name or 'blank'}_{number}"
        seen.add(candidate)
        result.append(candidate)
    return result


def replaced(series, kind: str, settings: dict):
    """A column with its values replaced, as a Replace values block says."""
    exact = tick(settings, "match_case")
    pairs = [(pair.get("find", ""), pair.get("put", "")) for pair in settings["replacements"]]
    if settings["mode"] == "part":
        result = series.astype("object")
        for find, put in pairs:
            pattern = re.compile(re.escape(find), 0 if exact else re.IGNORECASE)
            result = result.map(
                lambda item, p=pattern, n=put: (
                    p.sub(n.replace("\\", "\\\\"), item) if isinstance(item, str) else item
                )
            )
        return result
    empty = blank(series)
    result = series.astype("object").copy()
    done = empty & False
    for find, put in pairs:
        new = base.typed(put.strip(), kind) if put.strip() else None
        if not find.strip():
            hit = empty & ~done
        elif kind == TEXT and not exact:
            wanted = find.strip().lower()
            hit = series.map(lambda item, w=wanted: isinstance(item, str) and item.lower() == w)
            hit = hit.astype(bool) & ~done
        else:
            hit = (series == base.typed(find.strip(), kind)) & ~empty & ~done
        result = result.where(~hit, new)
        done |= hit
    return result.astype("float64") if kind == NUMBER else result


def tidy(item, settings: dict):
    if not isinstance(item, str):
        return item
    if tick(settings, "punctuation"):
        item = re.sub(r"[^\w\s]", "", item)
    if tick(settings, "digits"):
        item = re.sub(r"\d", "", item)
    if tick(settings, "spaces"):
        item = re.sub(r"\s+", " ", item)
    if tick(settings, "trim"):
        item = item.strip()
    match settings.get("case", ""):
        case "lower":
            item = item.lower()
        case "upper":
            item = item.upper()
        case "title":
            item = re.sub(r"(^|[\s\-(/])(\w)", lambda m: m[1] + m[2].upper(), item.lower())
        case "sentence":
            item = item[:1].upper() + item[1:].lower()
    return None if tick(settings, "empty") and not item.strip() else item


def extracted(frame, settings: dict):
    column, what = ["column", settings["column"], 0], settings["what"]

    def call(name, *more):
        return evaluate(["call", name, [column, *more], 0], frame)

    match what:
        case "first" | "last":
            return call("left" if what == "first" else "right", ["number", settings["count"]])
        case "from":
            return call("mid", ["number", settings["start"]], ["number", settings["count"]])
        case "word":
            words = frame[settings["column"]].map(
                lambda item: " ".join(item.split()) if isinstance(item, str) else None
            )
            return words.map(lambda item: base.split_part(item, " ", int(settings["word"])))
        case "between":
            return call("text_between", ["text", settings.get("after") or ""],
                        ["text", settings.get("before") or ""])  # fmt: skip
        case "number":
            return call("first_number")
        case "digits":
            return call("digits")
        case "letters":
            return frame[settings["column"]].map(
                lambda item: re.sub(r"[^A-Za-z]", "", item) if isinstance(item, str) else None
            )
    raise BlockError("Choose what to take.")


def quick(a, b, op: str):
    import numpy

    with numpy.errstate(all="ignore"):
        match op:
            case "+":
                result = a + b
            case "-":
                result = a - b
            case "*":
                result = a * b
            case "/":
                result = a / b.where(b != 0)
            case "percent_of":
                result = a / b.where(b != 0) * 100
            case "pct_change":
                result = (a - b) / b.abs().where(b != 0) * 100
            case "difference":
                result = (a - b).abs()
            case "min":
                result = a.where((a <= b) | b.isna(), b)
            case "max":
                result = a.where((a >= b) | b.isna(), b)
            case "power":
                result = a**b
            case "mod":
                result = a % b.where(b != 0)
            case "round":
                places = b.fillna(0).clip(-10, 10).astype(int)
                result = a.combine(places, lambda x, p: x if x != x else round_half_up(x, int(p)))
    return result.where(numpy.isfinite(result)).astype("float64")


def round_half_up(number: float, places: int) -> float:
    try:
        from .formula import round_half_up as rounding
    except ImportError:
        from formula import round_half_up as rounding
    return rounding(number, places)


def conditional(frame, settings: dict, columns: dict):
    import pandas

    kind = conditional_kind(settings, columns)

    def value_of(holder: dict, kind_key: str, value_key: str, column_key: str):
        if holder.get(kind_key, "value") == "column":
            return frame[holder[column_key]].astype("object")
        value = (holder.get(value_key) or "").strip()
        typed = base.typed(value, kind) if value else None
        return pandas.Series([typed] * len(frame), index=frame.index, dtype="object")

    result = value_of(settings, "otherwise_kind", "otherwise", "otherwise_column")
    for rule in reversed(settings["rules"]):
        passed = base.row_test(frame, rule, columns)
        result = value_of(rule, "then_kind", "then", "then_column").where(passed, result)
    return (
        pandas.to_numeric(result, errors="coerce").astype("float64") if kind == NUMBER else result
    )


def binned(frame, settings: dict):
    import pandas

    values = pandas.to_numeric(frame[settings["column"]], errors="coerce")
    method = settings["method"]
    if method == "edges":
        found, labels = bands(settings), []
        result = pandas.Series([None] * len(values), index=values.index, dtype="object")
        low = None
        for up_to, label in found:
            name = label or (f"over {show(low)}" if up_to is None else f"up to {show(up_to)}")
            hit = values.notna() & (values > low if low is not None else True)
            if up_to is not None:
                hit &= values <= up_to
            result = result.where(~(hit & result.isna()), name)
            labels.append(name)
            low = up_to
        return result
    count, by_number = int(settings["count"]), settings["labels"] == "number"
    within = settings.get("within") or []

    def cut(part):
        present = part.dropna()
        if present.empty:
            return pandas.Series([None] * len(part), index=part.index, dtype="object")
        if method == "quantile":
            # Ranks make every band possible, also with repeated values or few rows.
            codes = pandas.qcut(present.rank(method="first"), min(count, len(present)),
                                labels=False)  # fmt: skip
            spans = {band: (present[codes == band].min(), present[codes == band].max())
                     for band in set(codes)}  # fmt: skip
        else:
            codes, edges = pandas.cut(present, count, labels=False, retbins=True)
            edges = [present.min(), *list(edges)[1:]]
            spans = {band: (edges[band], edges[band + 1]) for band in range(count)}
        names = (
            codes + 1
            if by_number
            else codes.map(lambda band: f"{show(spans[band][0])} to {show(spans[band][1])}")
        )
        return names.reindex(part.index).astype("float64" if by_number else "object")

    if method == "quantile" and within:
        groups = [frame[name] for name in within]
        return (
            values.groupby(groups, dropna=False, group_keys=False).apply(cut).reindex(values.index)
        )
    return cut(values)


def row_wise(kind: str, rows, groups, settings: dict):
    """A running, moving or shifted figure, worked out in the rows' order."""
    import pandas

    if kind == "row_number":
        numbers = rows.groupby(groups, dropna=False).cumcount() if groups else \
            pandas.Series(range(len(rows)), index=rows.index)  # fmt: skip
        return (numbers + int(settings["start"])).astype("float64")
    if kind == "cumulative" and settings["how"] == "count":
        counts = rows.groupby(groups, dropna=False).cumcount() if groups else \
            pandas.Series(range(len(rows)), index=rows.index)  # fmt: skip
        return (counts + 1).astype("float64")
    values = rows[settings["column"]]
    if kind != "shift":
        values = pandas.to_numeric(values, errors="coerce").astype("float64")
    grouped = values.groupby(groups, dropna=False) if groups else None

    def each(work):
        return grouped.transform(work) if grouped is not None else work(values)

    match kind:
        case "shift":
            steps = int(settings["steps"]) * (1 if settings["direction"] == "previous" else -1)
            return grouped.shift(steps) if grouped is not None else values.shift(steps)
        case "cumulative":
            how = settings["how"]
            if how == "mean":
                return each(lambda part: part.expanding().mean())
            work = {"sum": "cumsum", "min": "cummin", "max": "cummax", "product": "cumprod"}[how]
            return getattr(grouped, work)() if grouped is not None else getattr(values, work)()
        case "rolling":
            size = int(settings["size"])
            least = size if tick(settings, "complete") else 1
            return each(
                lambda part: getattr(part.rolling(size, min_periods=least), settings["how"])()
            )
    raise BlockError("This kind of block doesn't exist.")


def across(table, how: str):
    import pandas

    match how:
        case "sum":
            return table.sum(axis=1, min_count=1)
        case "count":
            return table.notna().sum(axis=1).astype("float64")
        case "which_max" | "which_min":
            present = table.notna().any(axis=1)
            found = pandas.Series([None] * len(table), index=table.index, dtype="object")
            if present.any():
                picked = table[present].fillna(-math.inf if how == "which_max" else math.inf)
                found[present] = picked.idxmax(axis=1) if how == "which_max" else \
                    picked.idxmin(axis=1)  # fmt: skip
            return found
    return getattr(table, how)(axis=1)


def scaled(frame, settings: dict, columns: dict):
    import numpy

    values = frame[settings["column"]].astype("float64")
    within = settings.get("within") or []
    groups = [frame[name] for name in within]
    how = settings["how"]

    def each(work):
        if groups:
            return values.groupby(groups, dropna=False).transform(work)
        return values.map(base.constant(work(values)))

    with numpy.errstate(all="ignore"):
        match how:
            case "zscore":
                spread = each(lambda part: part.std())
                result = (values - each(lambda part: part.mean())) / spread.where(spread != 0)
            case "robust":
                spread = each(lambda part: part.quantile(0.75) - part.quantile(0.25))
                result = (values - each(lambda part: part.median())) / spread.where(spread != 0)
            case "minmax":
                low, high = each(lambda part: part.min()), each(lambda part: part.max())
                result = (values - low) / (high - low).where(high != low)
            case "percent_max":
                high = each(lambda part: part.max())
                result = values / high.where(high != 0) * 100
            case "index":
                name = settings["base_column"]
                wanted = base.typed(settings["base_value"].strip(), columns[name])
                if columns[name] == TEXT:
                    is_base = (
                        frame[name]
                        .map(lambda item: isinstance(item, str) and item.lower() == wanted.lower())
                        .astype(bool)
                    )
                else:
                    is_base = (frame[name] == wanted).fillna(False).astype(bool)
                based = values.where(is_base)
                if groups:
                    level = based.groupby(groups, dropna=False).transform("first")
                else:
                    first = based.dropna()
                    level = values.map(base.constant(first.iloc[0] if len(first) else numpy.nan))
                result = values / level.where(level != 0) * 100
    return result.where(numpy.isfinite(result)).astype("float64")


def profile(series, name: str, kind: str) -> dict:
    import pandas

    empty = blank(series)
    present = series[~empty]
    numbers = pandas.to_numeric(present, errors="coerce") if kind == NUMBER else None
    counts = present.astype("object").map(base.as_text_value).value_counts()
    return {
        "column": name,
        "type": {NUMBER: "numbers", TEXT: "text", FLAG: "true or false"}[kind],
        "rows": float(len(series)),
        "blanks": float(empty.sum()),
        "different": float(present.nunique()),
        "lowest": float(numbers.min()) if numbers is not None and numbers.notna().any() else None,
        "highest": float(numbers.max()) if numbers is not None and numbers.notna().any() else None,
        "mean": float(numbers.mean()) if numbers is not None and numbers.notna().any() else None,
        "median": float(numbers.median())
        if numbers is not None and numbers.notna().any()
        else None,
        "std": float(numbers.std()) if numbers is not None and numbers.notna().sum() > 1 else None,
        "most_common": str(counts.index[0]) if len(counts) else None,
        "example": base.as_text_value(present.iloc[0]) if len(present) else None,
    }
