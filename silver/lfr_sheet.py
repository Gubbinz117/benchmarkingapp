"""Read one sheet of a Local Financial Returns workbook into figures with their headings.

The workbooks are forms laid out for people: services across, with headings over up to three
rows, and lines of spending down, under section headings. Lines and services move between
years, so nothing here depends on a row or column number. It only says what the sheet says:
which names mean what is up to the rules (`lfr.py`).
"""

import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass

MARKS = re.compile(r"^(pass|fail|ok|check\b.*|£ ?(thousands|000s?)|\d{4}-\d\d)$", re.IGNORECASE)
YEAR = re.compile(r"\b20\d\d-\d\d\b")
UNIT = re.compile(r"^£ ?(thousands|000s?)$", re.IGNORECASE)
BLANKS = ("n/a", "n.a.", "na")  # a row of these in a check is no heading
ERRORS = ("#DIV/0!", "#REF!", "#N/A", "#VALUE!", "#NAME?", "#NUM!", "#NULL!")


@dataclass(frozen=True)
class Figure:
    section: str  # the last heading above, such as "Income"
    line: str
    service: tuple[str, ...]  # headings from the widest down, such as ("Roads", "Lighting")
    value: float | str  # text only where the sheet has text instead of a number
    row: int  # from 1, for tracing a figure back to the file
    column: int


def clean(value) -> str:
    return " ".join(str(value).split())


def plain(name: str) -> str:
    """For comparing names: case, spacing, punctuation, years and `&` don't matter."""
    name = YEAR.sub("", name).casefold().replace("&", " and ")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", name.replace("'", "").replace("’", "")).split())


def is_number(value) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def is_heading(cells: dict[int, object], label: int, units: bool = False) -> bool:
    """Whether a line names the columns: two or more names, and no figures.

    With `units`, a column headed only by its unit ("£ thousands") counts as named.
    """
    beyond = [value for column, value in cells.items() if column > label]
    if any(is_number(value) for value in beyond):
        return False
    if units and any(UNIT.match(clean(value)) for value in beyond):
        return True
    return sum(1 for v in beyond if is_name(v)) >= 2


def is_name(value) -> bool:
    """Whether a cell could name a column: not a check mark, an error or "n/a"."""
    text = clean(value)
    return not MARKS.match(text) and text not in ERRORS and text.casefold() not in BLANKS


def services(headings: list[dict[int, str]], width: int) -> dict[int, tuple[str, ...]]:
    """Each column's headings. A wide heading covers the columns after it, until the next one.

    A column with no heading of its own isn't a second figure for the one before: it's a check.
    """
    open_names = [""] * len(headings)
    found = {}
    for column in range(1, width + 1):
        for level, names in enumerate(headings):
            if column in names:
                open_names[level] = names[column]
                open_names[level + 1 :] = [""] * (len(headings) - level - 1)
        own = any(column in names for names in headings)
        found[column] = tuple(name for name in open_names if name) if own else ()
    return found


def label_column(rows: list[list]) -> int:
    """Where the line names are: the column with the most text beside figures."""
    counts: dict[int, int] = {}
    for row in rows:
        words = [
            column
            for column, value in enumerate(row, 1)
            if isinstance(value, str) and re.search(r"[A-Za-z]{3}", value)
        ]
        if words and any(is_number(value) for value in row[words[0] :]):
            counts[words[0]] = counts.get(words[0], 0) + 1
    return max(counts, key=counts.get) if counts else 0


def figures(
    rows: Iterable[Iterable],
    start: str = "",
    stop: str = "",
    is_line: Callable[[str], bool] = lambda name: False,
    sections: Iterable[str] = (),
    units: bool = False,
    repeats: bool = False,
) -> Iterator[Figure]:
    """Every figure on a sheet, or in its part between two headings that contain these words.

    A line with a name but no figures is a section heading, unless `is_line` knows better.
    `sections` are always headings: 2017-18 has a stray 0 beside one. With `units`, a column
    headed only "£ thousands" is read, for returns with one column of figures. With `repeats`,
    a column whose heading is repeated above a later block keeps the wider headings it had, so
    "General Fund" under "Funding Basis" stays apart from the one under "Statutory Accounts"; a
    row that only repeats headings names the block, as a section.
    """
    rows = [list(row) for row in rows]
    label, width = label_column(rows), max(map(len, rows), default=0)
    reading, section, headings, columns, in_headings = not start, "", [], {}, False
    before: dict[int, tuple[str, ...]] = {}  # the columns above the last block, for `repeats`
    for number, row in enumerate(rows, 1):
        cells = {c: v for c, v in enumerate(row, 1) if v not in (None, "") and clean(v)}
        name = clean(cells.get(label) or cells.get(label - 1) or "")
        name = "" if is_number(cells.get(label) or cells.get(label - 1)) else name
        if start and name and start in plain(name):
            reading, section, headings, columns, in_headings = True, "", [], {}, False
            continue
        if stop and reading and name and stop in plain(name):
            return
        if not reading or not cells:
            continue
        if is_heading(cells, label, units) or (in_headings and has_names(cells, label)):
            names = {
                c: clean(v)
                for c, v in cells.items()
                if c > label and (not MARKS.match(clean(v)) or (units and UNIT.match(clean(v))))
            }
            if not in_headings:
                if (
                    repeats
                    and columns
                    and all(
                        plain((columns.get(c) or ("",))[-1]) == plain(v) for c, v in names.items()
                    )
                ):
                    section = name or section  # only the same headings again
                    continue
                before = columns if repeats else {}
                headings, columns = [], {}
                section = (name or section) if repeats else ""
            in_headings = True
            headings.append(names)
            columns = services(headings, width)
            for column, heading in before.items():
                if (
                    heading
                    and columns.get(column)
                    and plain(heading[-1]) == plain(columns[column][-1])
                ):
                    columns[column] = heading
            continue
        beyond = {c: v for c, v in cells.items() if c > label and columns.get(c)}
        if not name:
            continue
        if plain(name) in sections:
            section, in_headings = name, False
            continue
        shown = {c: v for c, v in beyond.items() if is_number(v) or not MARKS.match(clean(v))}
        if not any(is_number(v) for v in beyond.values()):
            if not shown or (repeats and not is_line(plain(name))):
                if not is_line(plain(name)):
                    section = name
                in_headings = False
                continue
        in_headings = False
        for column, value in shown.items():
            value = value if is_number(value) else clean(value)
            yield Figure(section, name, columns[column], value, number, column)


def has_names(cells: dict[int, object], label: int) -> bool:
    """Whether a line inside a block of headings goes on with it, such as one more heading."""
    beyond = [value for column, value in cells.items() if column > label]
    return (
        bool(beyond)
        and not any(is_number(value) for value in beyond)
        and any(re.search(r"[A-Za-z]{3}", clean(value)) for value in beyond)
    )
