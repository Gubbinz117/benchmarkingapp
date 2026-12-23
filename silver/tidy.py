"""Read any source's table into tidy values, by the rules of its pack. No Django here.

Each value is one figure (or text) for one area, one period, one measure and any breakdowns
(`dims`), such as sex or the SIMD fifth. Wide files become long: many columns can give the
same measure with different breakdowns, as PHS gives `SpeechNoConcern` and `FineMotorNoConcern`.

**Periods stay as the source gives them** (user's point, 2026-12-21): a calendar year stays
`2024`, a month `2026-10`. Some LGBF indicators label calendar years as split years, so the
LGBF year each period belongs to is a separate field, by the table's own rule (`lgbf_year`),
proved against the LGBF's figures, and only used to line a source up with an indicator.

Names are found by what they say, never where they are: the header line by its column names
(case, spacing, punctuation and notes don't matter), columns by any of their known names.
A column the rules don't know is reported, never guessed. No-figure symbols are kept as a
flag, never read as zero.
"""

import csv
import io
import re
import zipfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date, datetime

from . import areas

SYMBOLS = {"z", ":", "c", "w", "u", "x", "*", "-", "..", "na", "n/a", "#n/a", "low", "[c]", "[w]",
           "[z]", "[u]", "[x]", "[low]", "~", "!"}  # fmt: skip
# "fraction": a share written 0 to 1, kept as published and shown as a percentage (engine 11).
UNITS = {"count", "percent", "fraction", "rate", "pounds", "thousand", "number", "tonnes", "text",
         "date"}  # fmt: skip
PERIODS = {"financial", "month", "calendar", "academic", "date", "quarter"}
YEAR_RULES = {"same", "year_starts", "year_ends", "none"}
HEADER_ROWS = 50
SPLIT = re.compile(r"^((?:19|20)\d\d)\s*[-/]\s*((?:19|20)?\d\d)$")
MONTH = re.compile(r"^((?:19|20)\d\d)\s*[-/]?\s*(0[1-9]|1[0-2])$")
YEAR = re.compile(r"^((?:18|19|20)\d\d)(?:\.0)?$")  # engine 9: from 1800
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
# Engine 11: "Apr 2021" or "April 2021"; "Apr-Jun 2021", "2021 Q2" or "Q2 2021" (calendar quarters).
NAMED_MONTH = re.compile(r"^([a-z]{3})[a-z]*\.?\s+((?:19|20)\d\d)$", re.I)
QUARTER_SPAN = re.compile(
    r"^(jan|apr|jul|oct)[a-z]*\s*(?:-|–|to)\s*(mar|jun|sep|dec)[a-z]*\s+((?:19|20)\d\d)$", re.I
)
# Engine 13: "2019 Quarter 1" too (public sector employment).
QUARTER = re.compile(
    r"^(?:((?:19|20)\d\d)\s*-?\s*Q(?:uarter\s*)?([1-4])|Q([1-4])\s+((?:19|20)\d\d))$", re.I
)
# Engine 13: a cell that is only a short note in brackets ("[a]": not available that year) is
# a mark, never a figure or words.
# So is "<4", a count too small to give.
MARKS_FROM = 13
MARK = re.compile(r"^(?:\[[a-z]{1,4}\]|<\s?\d{1,2})$", re.I)


class ReadError(ValueError):
    """The file can't be read by these rules. Nothing of it is used."""


def plain(name) -> str:
    """For comparing column names: case, spacing, punctuation and notes don't matter."""
    text = re.sub(r"\[[^\]]*\]|\((?:note|notes|r|p)[^)]*\)", " ", str(name), flags=re.I)
    return " ".join(re.sub(r"[^a-z0-9%£]+", " ", text.casefold().replace("&", " and ")).split())


def cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime) and value.time() == datetime.min.time():
        value = value.date()
    if isinstance(value, (date, datetime)):
        return value.isoformat()  # a workbook's date, written one way
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return " ".join(str(value).split())


# Files.


def named(sheet: str, wanted) -> bool:
    """Whether a sheet is one the rules name, by whole words: "Table 1" is not "Table 15"."""
    return not wanted or any(re.search(rf"\b{re.escape(plain(w))}\b", plain(sheet)) for w in wanted)


def sheets(content: bytes, kind: str, wanted=()) -> dict[str, list[list[str]]]:
    """The sheets of a file the rules name (every sheet if they name none) as rows of text
    cells. Others aren't read: a big workbook's every sheet would fill the memory. A CSV is one
    sheet called ""."""
    if kind == "csv":
        text = content.decode("utf-8-sig", "replace")
        return {"": [[cell(v) for v in row] for row in csv.reader(io.StringIO(text, newline=""))]}
    if kind in ("xlsx", "xlsm", "ods", "xls"):
        from python_calamine import CalamineWorkbook

        try:
            book = CalamineWorkbook.from_filelike(io.BytesIO(content))
        except Exception as error:
            raise ReadError(f"The workbook can't be opened ({type(error).__name__})") from error
        found = {}
        for name in book.sheet_names:
            if not named(name, wanted):
                continue
            try:
                rows = book.get_sheet_by_name(name).to_python(skip_empty_area=False)
            except Exception:
                continue  # a chart or a damaged sheet: other sheets may still be read
            found[name] = [[cell(v) for v in row] for row in rows]
        return found
    if kind == "zip":
        raise ReadError("A zip file needs a member chosen first (`member`)")
    raise ReadError(f"Files of type {kind} can't be read as tables")


def member(content: bytes, pattern: str | list[str]) -> tuple[bytes, str]:
    """The one file in a zip whose name matches the pattern, and its type. Engine 11: a list
    of patterns, any of which may match (a file renamed between years), still only one file."""
    patterns = [pattern] if isinstance(pattern, str) else pattern
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        names = [n for n in archive.namelist() if any(re.search(p, n, re.I) for p in patterns)]
        if len(names) != 1:
            raise ReadError(f"{len(names)} files in the zip match {pattern!r}")
        name = names[0]
        return archive.read(name), name.rsplit(".", 1)[-1].lower()


# Periods.


def period(value: str, kind: str) -> str:
    """The period as the source means it, written one way: 2024-25, 2024, 2024-10 or a date."""
    text = cell(value)
    if kind in ("financial", "academic"):
        if kind == "financial" and (match := re.match(r"^FYE\s*((?:19|20)\d\d)$", text, re.I)):
            end = int(match[1])  # engine 11: the financial year ending
            return f"{end - 1}-{end % 100:02d}"
        if match := SPLIT.match(text):
            first, second = match[1], match[2][-2:]
            if f"{(int(first) + 1) % 100:02d}" != second:
                raise ValueError(f"{text} isn't a year and the next")
            return f"{first}-{second}"
        if (match := re.match(r"^((?:19|20)\d\d)((?:19|20)?\d\d)$", text)) and len(text) in (6, 8):
            return period(f"{match[1]}-{match[2]}", kind)
    elif kind == "month":
        if match := MONTH.match(text):
            return f"{match[1]}-{match[2]}"
        if (match := NAMED_MONTH.match(text)) and match[1].lower() in MONTHS:
            return f"{match[2]}-{MONTHS.index(match[1].lower()) + 1:02d}"
    elif kind == "quarter":
        if match := QUARTER_SPAN.match(text):
            start, end = MONTHS.index(match[1].lower()), MONTHS.index(match[2].lower())
            if end == start + 2:
                return f"{match[3]}-Q{start // 3 + 1}"
        if match := QUARTER.match(text):
            return f"{match[1] or match[4]}-Q{match[2] or match[3]}"
        if match := re.match(r"^((?:19|20)\d\d)-(\d\d)-\d\d", text):
            return f"{match[1]}-{match[2]}"
    elif kind == "calendar":
        if match := YEAR.match(text):
            return match[1]
        # Engine 11: two years pooled, as the household survey's "2007/2008" (never "2007/08").
        if (match := re.match(r"^((?:19|20)\d\d)\s*/\s*((?:19|20)\d\d)$", text)) and int(
            match[2]
        ) == int(match[1]) + 1:
            return f"{match[1]}-{match[2]}"
    elif kind == "date":
        if match := re.match(r"^((?:19|20)\d\d)-(\d\d)-(\d\d)", text):
            return match[0]
    raise ValueError(f"{text!r} isn't a {kind} period")


def lgbf_year(found: str, kind: str, rule: str) -> str:
    """The LGBF year a source's period is compared with, by the table's proved rule, or ""."""
    if rule == "none":
        return ""
    start = int(found[:4])
    if kind in ("financial", "academic"):
        return found if rule == "same" else ""
    if kind in ("month", "date", "quarter"):
        month = int(found[5:7]) if kind != "quarter" else int(found[-1]) * 3 - 2
        start = start if month >= 4 else start - 1  # April to March
        return f"{start}-{(start + 1) % 100:02d}"
    if rule == "year_ends":
        start -= 1
    elif rule != "year_starts":
        return ""
    return f"{start}-{(start + 1) % 100:02d}"


# Values.


def number(text: str) -> float | None:
    clean = text.replace(",", "").replace("£", "").strip()
    if clean.endswith("%"):
        clean = clean[:-1]
    try:
        return float(clean)
    except ValueError:
        return None


@dataclass
class Value:
    area: str
    area_type: str
    area_code: str
    period: str
    year: str
    measure: str
    dims: dict
    value: float | None
    text: str = ""
    flag: str = ""

    @property
    def key(self) -> tuple:
        return (self.area, self.period, self.measure, tuple(sorted(self.dims.items())))


@dataclass
class Reading:
    values: list[Value] = field(default_factory=list)
    unknown_columns: list[str] = field(default_factory=list)
    unknown_values: dict[str, list[str]] = field(default_factory=dict)  # by breakdown
    problems: list[str] = field(default_factory=list)
    place: dict = field(default_factory=dict)  # {"sheet", "line"}


# Finding the table.


def names_of(spec: dict) -> dict[str, str]:
    """Every column name the rules know, to what it is: area, period, a breakdown or a measure."""
    found = {}
    for part in ("area", "period"):
        if part in spec:
            for name in spec[part]["names"]:
                found[plain(name)] = part
            for name in spec[part].get("flag", []):
                found[plain(name)] = f"{part}:flag"
    for key, item in spec.get("dims", {}).items():
        for name in item["names"]:
            found[plain(name)] = f"dim:{key}"
        for name in item.get("flag", []):
            found[plain(name)] = f"dim:{key}:flag"
    for key, item in spec["measures"].items():
        # `occurrence`: the nth column of that name, where a file repeats a name.
        nth = item.get("occurrence", 1)
        for name in item["names"]:
            found[plain(name) + (f"#{nth}" if nth > 1 else "")] = f"measure:{key}"
        for name in item.get("flag", []):
            found[plain(name)] = f"measure:{key}:flag"
    for name in spec.get("ignore", []):
        if YEAR_MARK in name:
            continue  # engine 12: a pattern (`year_patterns`)
        # Engine 11: "name#2" ignores only the second column of that name (a repeated total).
        if match := re.match(r"^(.*)#(\d)$", name):
            found[f"{plain(match[1])}#{match[2]}"] = "ignore"
        else:
            found[plain(name)] = "ignore"
    return found


YEAR_MARK = "{year}"


def year_patterns(spec: dict) -> list[re.Pattern]:
    """Engine 12: ignored names with `{year}` in them, for columns renamed as years roll on:
    "Complaints_upheld_{year}" is Complaints_upheld_2627, _2526 and so on (four digits, or a
    split year such as 2026-27)."""
    found = []
    for name in spec.get("ignore", []):
        if YEAR_MARK in name:
            words = re.escape(plain(name.replace(YEAR_MARK, "1111yr")))
            found.append(
                re.compile(words.replace("1111yr", r"(?:19|20)?\d\d(?: ?(?:19|20)?\d\d)?"))
            )
    return found


def header_of(rows: list[list[str]], line: int, spec: dict) -> list[str]:
    """The header's names. On two lines, a name above carries right over blank cells (merged
    cells), and is joined to the one below: "Generated (tonnes)" over "Original", "Revised"."""
    if spec.get("header_lines", 1) == 1:
        return rows[line]
    upper, lower = rows[line], rows[line + 1] if line + 1 < len(rows) else []
    names, carried = [], ""
    for position in range(max(len(upper), len(lower))):
        above = upper[position] if position < len(upper) else ""
        below = lower[position] if position < len(lower) else ""
        carried = above if above.strip() else (carried if below.strip() else "")
        names.append(f"{carried} {below}".strip())
    return names


def is_period(text: str, kind: str) -> bool:
    try:
        period(text, kind)
    except ValueError:
        return False
    return bool(text.strip())


def find_header(book: dict[str, list[list[str]]], spec: dict) -> tuple[str, int]:
    """The sheet and line of the header: the one with the most known names, which must be clear."""
    known, wanted = names_of(spec), spec.get("sheet", [])
    scores = []
    for name, rows in book.items():
        if not named(name, wanted):
            continue
        for number_, row in enumerate(rows[:HEADER_ROWS]):
            row = header_of(rows, number_, spec)
            score = len({known[plain(v)] for v in row if plain(v) in known})
            if across := spec.get("periods_across", {}).get("kind"):
                # Engine 11: years as the columns' names count as the period, found.
                score += sum(1 for v in row if is_period(across_name(v)[0], across)) >= 2
            if score:
                scores.append((score, name, number_))
    if not scores:
        raise ReadError("No sheet has the known column names")
    scores.sort(key=lambda s: -s[0])
    best = scores[0]
    needed = {"area", "period"} & set(spec)
    header = header_of(book[best[1]], best[2], spec)
    if spec.get("area", {}).get("unnamed") and any(not plain(v) for v in header):
        needed.discard("area")  # engine 11: found by its names in `read_rows`
    if "files" in spec.get("area", {}):
        needed.discard("area")  # engine 11: given by the file
    if needed - {known[plain(v)] for v in header if plain(v) in known}:
        raise ReadError("The header lacks the area or the period column")
    tied = {name for score, name, _ in scores if score == best[0]}
    if len(tied) > 1:
        # Engine 11: of sheets that fit equally, the one whose whole name the rules give
        # ("Data", not "DATA_NI20"). Two such, or none, and the file is refused.
        exact = [n for n in tied if any(plain(n) == plain(w) for w in wanted)]
        if len(exact) != 1:
            other = sorted(tied - {best[1]})[0]
            raise ReadError(f"Two sheets fit equally: {best[1]!r} and {other!r}")
        best = next(item for item in scores if item[1] == exact[0] and item[0] == best[0])
    return best[1], best[2]


def read(
    content: bytes,
    kind: str,
    spec: dict,
    spellings: dict | None = None,
    file: str = "",
    engine: int = 0,
) -> Reading:
    """Read one file by one table's rules. Raises ReadError if it can't be read at all.
    `file` is the file's key, for rules that give each file's period (`period_of_file`).
    `engine` is the one the pack needs (0: the newest): a reading that changed with an engine
    keeps its old way for older packs, so their saved figures never change unasked."""
    spec = {**spec, "engine_is": engine or MARKS_FROM}
    if "earlier" in spec:
        spec = layout_for(spec, file)
    found = [(key, item) for key, item in spec.get("dims", {}).items() if "parts" in item]
    if not found:
        return read_part(content, kind, spec, spellings, file)
    # Engine 11: a breakdown given by where each table lies, such as one table per school sector
    # on its own sheet, or one under another between their headings. Each is read on its own.
    key, item = found[0]
    whole, seen = Reading(), set()
    for value, where in item["parts"].items():
        part = {**spec, "dims": {**spec["dims"], key: {**item, "is": value}}}
        if "sheet" in where:
            part["sheet"] = [where["sheet"]]
        if "from" in where or "to" in where:
            part["section"] = {k: where[k] for k in ("from", "to") if k in where}
        reading = read_part(content, kind, part, spellings, file)
        for got in reading.values:
            if got.key in seen:
                raise ReadError(f"Two figures for {got.area}, {got.period}, {got.measure}")
            seen.add(got.key)
        whole.values += reading.values
        whole.unknown_columns += [
            c for c in reading.unknown_columns if c not in whole.unknown_columns
        ]
        for dim, values in reading.unknown_values.items():
            whole.unknown_values[dim] = sorted(set(whole.unknown_values.get(dim, [])) | set(values))
        whole.problems += reading.problems
        whole.place.setdefault("parts", {})[value] = reading.place
    return whole


def read_part(
    content: bytes, kind: str, spec: dict, spellings: dict | None = None, file: str = ""
) -> Reading:
    """One table of a file, where the rules say it is."""
    if kind == "zip":
        content, kind = member(content, spec["member"])
    if "period_of_file" in spec:
        item = spec["period_of_file"]
        if "family" in spec:  # engine 12: "newest" as well as "each"
            found = period_of_key(file, item["kind"])
        elif file not in item["files"]:
            raise ReadError(f"The rules give no period for {file or 'this file'}")
        else:
            found = period(item["files"][file], item["kind"])
        year = lgbf_year(found, item["kind"], spec.get("lgbf_year", "same"))
        spec = {**spec, "period_is": found, "year_is": year}
    if any("files" in item for item in spec.get("dims", {}).values()):
        # Engine 11: a breakdown given by the file, such as an age group's own workbook.
        if not all(file in item.get("files", {file: ""}) for item in spec["dims"].values()):
            raise ReadError(f"The rules give no breakdown for {file or 'this file'}")
        spec = {**spec, "dims": {
            key: {**item, "is": item["files"][file]} if "files" in item else item
            for key, item in spec["dims"].items()
        }}  # fmt: skip
    book, skipped = section(sheets(content, kind, spec.get("sheet", [])), spec)
    if "answers" in spec:
        # Engine 11: an answer a line, years or groups across (the household survey).
        sheet = only_sheet(book)
        header, body, spec, line = unanswer(book[sheet], spec)
        return read_rows(header, body, spec, spellings, {"sheet": sheet, "line": line + 1})
    if "blocks" in spec:
        # Engine 11: years side by side in blocks of columns (planning's five years).
        sheet = only_sheet(book)
        rows = book[sheet]
        header, body, spec, line = unblock(rows, spec)
        return read_rows(header, body, spec, spellings, {"sheet": sheet, "line": line + 1})
    if "areas_across" in spec:
        sheet, line = find_across(book, spec, spellings)
    else:
        sheet, line = find_header(book, spec)
    rows, lines = book[sheet], spec.get("header_lines", 1)
    header, rows = header_of(rows, line, spec), rows[line + lines :]
    if "files" in spec.get("area", {}):
        header, rows, spec = area_of_file(header, rows, spec, file)
    if "areas_across" in spec:
        header, rows, spec = melt(header, rows, spec)
    return read_rows(
        header, rows, spec, spellings,
        {"sheet": sheet, "line": line + lines + skipped.get(sheet, 0)},
    )  # fmt: skip


# Engine 11: what an earlier layout of a family's files may give in place of the table's own.
LAYOUT = {"sheet", "area", "measures", "areas_across", "ignore", "section", "header_lines"}


def layout_of(spec: dict, item: dict) -> dict:
    """A table's rules for files in an earlier layout: the layout's own parts in place of the
    table's. A layout without `areas_across` has the areas down the side."""
    merged = {k: v for k, v in spec.items() if k not in ("earlier", "areas_across")}
    return {**merged, **{k: v for k, v in item.items() if k != "to"}}


def layout_for(spec: dict, file: str) -> dict:
    """The rules for one file of a family: the first earlier layout that its period ends by."""
    stamp = re.sub(r"^.*_", "", file)
    for item in spec.get("earlier", []):
        if stamp <= item["to"]:
            return layout_of(spec, item)
    return {k: v for k, v in spec.items() if k != "earlier"}


def only_sheet(book: dict) -> str:
    if len(book) != 1:
        raise ReadError(f"{len(book)} sheets fit the rules' names, not one")
    return next(iter(book))


BLOCK_PERIOD = "\x00period"


def unblock(rows: list[list[str]], spec: dict) -> tuple[list, list, dict, int]:
    """Engine 11: a table whose years stand side by side, each in a block of the same columns
    (planning's "2025/26", then "2024/25" ...), turned to one line per area and year. The line
    with the area column's name is found; `blocks` gives where the years, the measures' names
    and (if any) their groups are, as lines above (-1) or below (+1) it. A block is the shortest
    run of columns whose names then repeat; there must be as many years as blocks, and each
    year's label must lie inside its own block, or nothing is read. A measure's name is its
    group's and its own, "Group: Name", the group carried across its columns."""
    item, wanted = spec["blocks"], {plain(n) for n in spec["area"]["names"]}
    found = [(n, c) for n, row in enumerate(rows[:HEADER_ROWS]) for c, v in enumerate(row)
             if plain(v) in wanted]  # fmt: skip
    if len(found) != 1:
        raise ReadError(f"{len(found)} lines name the area column")
    line, at = found[0]

    def cells(offset: int) -> list[str]:
        n = line + offset
        if not 0 <= n < len(rows):
            raise ReadError("The year or measure line isn't there")
        return [" ".join(str(v).split()) for v in rows[n]]

    years, names_ = cells(item["years"]), cells(item["measures"])
    groups = cells(item["groups"]) if "groups" in item else None
    columns = [c for c in range(at + 1, len(names_)) if plain(names_[c])]
    if not columns or columns != list(range(columns[0], columns[-1] + 1)):
        raise ReadError("The measures' columns aren't side by side")
    full, group = [], ""
    for c in columns:
        if groups is not None:
            group = groups[c] if c < len(groups) and plain(groups[c]) else group
        full.append(f"{group}: {names_[c]}" if groups is not None else names_[c])
    keys = [plain(f) for f in full]
    width = next(w for w in range(1, len(keys) + 1)
                 if len(keys) % w == 0 and keys == keys[:w] * (len(keys) // w))  # fmt: skip
    count = len(keys) // width
    # Only the years count: the line may hold other words, such as generated names ("Column7").
    # A year may carry a stray generated number after it ("2023/24 16").
    years = [re.sub(r"^(\S+)\s+\d{1,3}$", r"\1", y) for y in years]
    # A year the publisher mistyped, as the rules spell it out ("20223/24" is 2023/24).
    years = [item.get("spellings", {}).get(y, y) for y in years]
    labels = [(c, years[c]) for c in range(at + 1, len(years)) if is_period(years[c], item["kind"])]
    if len(labels) != count:
        raise ReadError(f"{len(labels)} years for {count} blocks of columns")
    if len({period(label, item["kind"]) for _, label in labels}) != len(labels):
        raise ReadError("Two blocks give the same year")
    periods = []
    for k, (c, label) in enumerate(labels):
        first = columns[0] + k * width
        if not first <= c < first + width:
            raise ReadError(f"The year {label!r} lies outside its block of columns")
        periods.append(label)
    start = line + max(item["years"], item["measures"], item.get("groups", 0), 0) + 1
    body = []
    for row in rows[start:]:
        area = row[at] if at < len(row) else ""
        for k, label in enumerate(periods):
            first = columns[0] + k * width
            body.append([area, label, *(row[c] if c < len(row) else "" for c in
                                        range(first, first + width))])  # fmt: skip
    header = [spec["area"]["names"][0], BLOCK_PERIOD, *full[:width]]
    spec = {**spec, "period": {"names": [BLOCK_PERIOD], "kind": item["kind"]}}
    return header, body, spec, start - 1


ACROSS = "\x00across"


def unanswer(rows: list[list[str]], spec: dict) -> tuple[list, list, dict, int]:
    """Engine 11: a table with an area column, a label column whose words name each line's
    measure ("Libraries - Very/fairly satisfied", "Base - Libraries"), and the years, or a
    breakdown's groups, as the other columns: one line per area and column, a column per
    measure. A label the rules don't know refuses the file, unless `skip` names it."""
    item = spec["answers"]
    areas_, labels = {plain(n) for n in spec["area"]["names"]}, {plain(n) for n in item["label"]}
    found = [
        n for n, row in enumerate(rows[:HEADER_ROWS])
        if areas_ & {plain(v) for v in row} and labels & {plain(v) for v in row}
    ]  # fmt: skip
    if len(found) != 1:
        raise ReadError(f"{len(found)} lines name the area and label columns")
    line = found[0]
    head = [plain(v) for v in rows[line]]
    at_area = next(n for n, v in enumerate(head) if v in areas_)
    at_label = next(n for n, v in enumerate(head) if v in labels)
    ignored = {plain(n) for n in spec.get("ignore", [])}
    across = [
        n for n, v in enumerate(head)
        if v and n not in (at_area, at_label) and n > at_label and v not in ignored
    ]  # fmt: skip
    if not across:
        raise ReadError("No columns across")
    if item["across"] == "period":
        for n in across:
            if not is_period(rows[line][n], item["kind"]):
                raise ReadError(f"{rows[line][n]!r} isn't a {item['kind']} period")
    measures = {plain(n): key for key, m in spec["measures"].items() for n in m["names"]}
    skip = {plain(n) for n in item.get("skip", [])}
    lines: dict[tuple, dict[str, str]] = {}
    for row in rows[line + 1 :]:

        def get(n, row=row):
            return row[n] if n < len(row) else ""

        label = plain(get(at_label))
        if not label or label in skip:
            continue  # a note, a blank line, or a line the rules leave out ("All")
        if label not in measures:
            raise ReadError(f"Unknown line {get(at_label)!r}")
        for n in across:
            cell_ = lines.setdefault((get(at_area), rows[line][n]), {})
            if measures[label] in cell_:
                raise ReadError(f"Two lines are {measures[label]} for {get(at_area)!r}")
            cell_[measures[label]] = get(n)
    seen = [k for k in spec["measures"] if any(k in v for v in lines.values())]
    out = [[area, col, *(v.get(k, "") for k in seen)] for (area, col), v in lines.items()]
    header = [spec["area"]["names"][0], ACROSS, *(f"\x00{k}" for k in seen)]
    spec = {**spec, "measures": {
        k: {**m, "names": [f"\x00{k}"]} for k, m in spec["measures"].items()
    }}  # fmt: skip
    if item["across"] == "period":
        spec["period"] = {"names": [ACROSS], "kind": item["kind"]}
    else:
        dim = item["across"]
        spec["dims"] = {**spec["dims"], dim: {**spec["dims"][dim], "names": [ACROSS]}}
    return header, out, spec, line


FILE_AREA = "\x00file area"


def area_of_file(header: list, rows: list, spec: dict, file: str) -> tuple[list, list, dict]:
    """Engine 11: a file that is one council's own (its climate report), the council named by
    the rules for the file, or for its family (`ccr_stirling` for `ccr_stirling_2024`)."""
    given = spec["area"]["files"]
    family = re.sub(r"_(19|20)\d\d(\d\d)?$", "", file)
    area = given.get(file) or given.get(family)
    if not area:
        raise ReadError(f"The rules name no council for {file or 'this file'}")
    rows = [[area if any(row) else "", *row] for row in rows]
    spec = {**spec, "area": {**spec["area"], "names": [FILE_AREA], "by": "name"}}
    return [FILE_AREA, *header], rows, spec


def in_range(stamp: str, family: dict) -> bool:
    """A saved file's period (`202603`) within a family's `from` and `to`, both kept, and in
    its `months` if it names some (engine 12: each March's file of a monthly family)."""
    if family.get("months") and (len(stamp) != 6 or int(stamp[4:]) not in family["months"]):
        return False
    return family.get("from", "") <= stamp and (not family.get("to") or stamp <= family["to"])


def period_of_key(file: str, kind: str) -> str:
    """Engine 11: a file's period from its own key, as its finder saved it: `swf_202603` is the
    quarter ending March 2026; `dhp_202603` (financial) the year ending then, 2025-26; `csw_2024`
    the year 2024 (2024-25 for split years); `ci_202611` (month) November 2026."""
    match = re.search(r"_((?:19|20)\d\d)(0[1-9]|1[0-2])?$", file)
    if not match or (kind == "quarter" and not match[2]):
        raise ReadError(f"No {kind} period in the file's name {file or '(none)'}")
    year = int(match[1])
    if kind == "quarter":
        return f"{year}-Q{(int(match[2]) - 1) // 3 + 1}"
    if kind in ("financial", "academic") and match[2]:
        year = year - 1 if int(match[2]) <= (3 if kind == "financial" else 8) else year
        return f"{year}-{(year + 1) % 100:02d}"
    if kind == "month" and match[2]:
        return period(f"{year}-{match[2]}", kind)  # engine 12: a monthly file, `ci_202611`
    if match[2]:
        raise ReadError(f"A {kind} period can't be read from {file}")
    if kind in ("financial", "academic"):
        return f"{year}-{(year + 1) % 100:02d}"
    return period(str(year), kind)


AREA_ACROSS, VALUE_ACROSS = "\x00area", "\x00value"


def melt(header: list[str], rows: list[list[str]], spec: dict) -> tuple[list, list, dict]:
    """Engine 11: a table with the areas as its columns (`areas_across`), turned to one line per
    area. The columns the rules name (period, breakdowns) stay; every other named column is an
    area, found by the area rules as usual. With `label`, that column's words name the measure
    (a row each for "Accepted", "Spend this quarter"...), so each measure keeps its own unit.
    With `until_blank`, the table ends at its first blank line; with `ends_at`, at the first
    line whose first cell holds one of those words (a comparison or a summary line below)."""
    known = names_of({**{k: v for k, v in spec.items() if k != "area"}, "measures": {}})
    label = {plain(n) for n in spec["areas_across"].get("label", [])}
    if spec["areas_across"].get("until_blank"):
        # The table ends at its first blank line: another may follow (by gender, by age).
        rows = rows[: next((n for n, row in enumerate(rows) if not any(map(plain, row))), None)]
    if ends := [f" {plain(w)} " for w in spec["areas_across"].get("ends_at", [])]:
        # Or at the first line whose first words hold these: "Apr-Jun 2026 compared with ...".
        def ending(row: list[str]) -> bool:
            first = f" {plain(next((v for v in row if str(v).strip()), ''))} "
            return any(word in first for word in ends)

        rows = rows[: next((n for n, row in enumerate(rows) if ending(row)), None)]
    ignored = {plain(n) for n in spec.get("ignore", [])}
    kept = [n for n, name in enumerate(header) if plain(name) in known and plain(name) not in label]
    at = next((n for n, name in enumerate(header) if plain(name) in label), None)
    if label and at is None:
        raise ReadError("The label column isn't there")
    if spec["areas_across"].get("unnamed_label"):
        # The blank-headed column whose lines are the measures' names: by what it holds.
        words = {plain(n) for item in spec["measures"].values() for n in item["names"]}
        counts = {
            n: sum(1 for row in rows if n < len(row) and plain(row[n]) in words)
            for n, name in enumerate(header) if not plain(name)
        }  # fmt: skip
        best = sorted(counts.items(), key=lambda item: -item[1])
        if not best or not best[0][1] or len(best) > 1 and best[1][1] == best[0][1]:
            raise ReadError("No one unnamed column names the measures")
        at, label = best[0][0], {""}
    areas = [
        n for n, name in enumerate(header)
        if plain(name) and n not in kept and n != at and plain(name) not in ignored
    ]  # fmt: skip
    if not areas:
        raise ReadError("No column is an area")

    def get(row, n):
        return row[n] if n < len(row) else ""

    spec = {**spec, "area": {**spec["area"], "names": [AREA_ACROSS], "by": "name"}}
    if at is None:
        key = next(iter(spec["measures"]))
        spec["measures"] = {key: {**spec["measures"][key], "names": [VALUE_ACROSS]}}
        out = [
            [*(get(row, n) for n in kept), header[a], get(row, a)] for row in rows for a in areas
        ]
        return [*(header[n] for n in kept), AREA_ACROSS, VALUE_ACROSS], out, spec
    # A measure per label: one line per area and the kept columns, a column per measure.
    measures = {
        plain(name): key for key, item in spec["measures"].items() for name in item["names"]
    }
    order = list(dict.fromkeys(spec["measures"]))
    lines: dict[tuple, dict[str, str]] = {}
    for row in rows:
        what = measures.get(plain(get(row, at)))
        if what is None:
            continue  # not a measure: a blank line, a heading or a note
        for a in areas:
            line = lines.setdefault((*(get(row, n) for n in kept), header[a]), {})
            if what in line:
                raise ReadError(f"Two lines are {what}")
            line[what] = get(row, a)
    spec["measures"] = {k: {**item, "names": [f"\x00{k}"]} for k, item in spec["measures"].items()}
    out = [[*key, *(line.get(k, "") for k in order)] for key, line in lines.items()]
    return [*(header[n] for n in kept), AREA_ACROSS, *(f"\x00{k}" for k in order)], out, spec


NUMBER_MARK = "{n}"


def starts(row: list[str], words: str) -> bool:
    """The line's first words are these: "Proportion [%] of employees ..." for "Proportion"."""
    # Engine 11: the words may run on into the next cells ("3b" | "Breakdown of ...").
    first = f"{plain(' '.join(str(value) for value in row if str(value).strip()))} "
    if NUMBER_MARK in words or YEAR_MARK in words:
        # Engine 13: `{n}` is any table number ("Table {n}: Homelessness applications" is
        # Table 1a's heading this year and Table 2's the next), for tables renumbered yearly;
        # `{year}` any year ("... at 31 March: {year}", not "... at 31 March as a proportion").
        words = words.replace(NUMBER_MARK, " 1111nn ").replace(YEAR_MARK, " 1111yr ")
        pattern = re.escape(plain(words)).replace("1111nn", r"\d+[a-z]?")
        pattern = pattern.replace("1111yr", r"(?:19|20)\d\d(?: (?:19|20)?\d\d)?")
        return bool(re.match(f"{pattern} ", first))
    return first.startswith(f"{plain(words)} ")


def section(book: dict, spec: dict) -> tuple[dict, dict[str, int]]:
    """Engine 10: only the lines after the line starting `from`, up to one starting `to`, for
    sheets with two tables one under the other. Sheets without it are left out. Returns the cut
    sheets and how many lines each lost above, so places still count from the sheet's top."""
    if "section" not in spec:
        return book, {}
    first, last = spec["section"].get("from", ""), spec["section"].get("to", "")
    cut, skipped = {}, {}
    for name, rows in book.items():
        # Engine 11: with only `to`, from the sheet's top (a table above its notes).
        found = [n for n, row in enumerate(rows) if starts(row, first)] if first else [-1]
        if not found:
            continue
        if len(found) > 1:
            raise ReadError(f"Two lines in {name!r} begin {first!r}")
        rows = rows[found[0] + 1 :]
        if last:
            rows = rows[: next((n for n, row in enumerate(rows) if starts(row, last)), len(rows))]
        cut[name], skipped[name] = rows, found[0] + 1
    return cut, skipped


def period_note(raw: str) -> tuple[str, str]:
    """Engine 13: a period cell with a short note in brackets ("2025-2026 [n]": provisional)
    is the period, and the note is each figure's flag on that line. Other cells are as given."""
    if match := re.fullmatch(r"(.*?)\s*\[([a-z]{1,4})\]", raw.strip(), re.I):
        return match[1], match[2].lower()
    return raw, ""


def across_name(name: str) -> tuple[str, str]:
    """A period column's name without its notes, and "p" or "r" if it's provisional or revised."""
    found = re.findall(r"\[([^\]]*)\]", name)
    note = next((n.strip().lower() for n in found if n.strip().lower() in ("p", "r")), "")
    return " ".join(re.sub(r"\[[^\]]*\]", " ", name).split()), note


def measure_words(name: str, words) -> str:
    """The rest of a period column's name once a measure's words are taken from its start or
    end, without anything in brackets ("(%)"), or "" if they aren't there."""
    raw = " ".join(re.sub(r"\([^)]*\)", " ", name).split()).split()
    for spelling in [words] if isinstance(words, str) else words:
        for size in range(1, len(raw)):
            if plain(" ".join(raw[:size])) == plain(spelling):
                return " ".join(raw[size:])
            if plain(" ".join(raw[-size:])) == plain(spelling):
                return " ".join(raw[:-size])
    return ""


def find_across(book: dict[str, list[list[str]]], spec: dict, spellings) -> tuple[str, int]:
    """Engine 11: the header of a table with areas as its columns, the line naming the most
    councils (at least three). Of sheets that fit equally, the one the rules name exactly."""
    names = {plain(name) for name in (spellings or {})}
    names |= {plain(s) for found in (spellings or {}).values() for s in found}
    scores = []
    for name, rows in book.items():
        if not named(name, spec.get("sheet", [])):
            continue
        for number_ in range(min(len(rows), HEADER_ROWS)):
            score = sum(1 for v in header_of(rows, number_, spec) if plain(v) in names)
            if score >= 3:
                scores.append((score, name, number_))
    if not scores:
        raise ReadError("No line names the councils")
    best = max(score for score, _, _ in scores)
    found = [(name, line) for score, name, line in scores if score == best]
    if len({name for name, _ in found}) > 1:
        exact = [i for i in found if any(plain(i[0]) == plain(w) for w in spec.get("sheet", []))]
        if len(exact) != 1:
            raise ReadError(f"Two sheets fit equally: {found[0][0]!r} and {found[1][0]!r}")
        found = exact
    if len(found) > 1:
        raise ReadError(f"Two lines name the councils, {found[0][1] + 1} and {found[1][1] + 1}")
    return found[0]


def unnamed_area(header: list[str], rows: list[list[str]], spellings) -> int:
    """Engine 11: the area column when its heading is blank, the one blank-headed column whose
    lines are councils' names: found by what it holds, never by where it is."""
    names = {plain(name) for name in (spellings or {})}
    names |= {plain(s) for found in (spellings or {}).values() for s in found}
    counts = {
        position: sum(1 for row in rows if position < len(row) and plain(row[position]) in names)
        for position, name in enumerate(header)
        if not plain(name)
    }
    best = sorted(counts.items(), key=lambda item: -item[1])
    if not best or best[0][1] == 0:
        raise ReadError("No unnamed column holds councils' names")
    if len(best) > 1 and best[1][1] == best[0][1]:
        raise ReadError("Two unnamed columns hold councils' names")
    return best[0][0]


def read_rows(
    header: list[str], rows: Iterable[list[str]], spec: dict, spellings=None, place=None
) -> Reading:
    reading, known = Reading(place=place or {}), names_of(spec)
    patterns = year_patterns(spec)
    columns: dict[str, int] = {}
    across = spec.get("periods_across", {}).get("kind")
    times: dict[str, int] = {}
    notes: dict[str, str] = {}  # engine 10: "2025 [p]" is 2025, provisional
    # Engine 11: nothing right of this column is the table's (notes typed beside a form).
    stops = {plain(n) for n in spec.get("ends_at_column", [])}
    last = next((n for n, name in enumerate(header) if plain(name) in stops), None)
    for position, name in enumerate(header):
        if last is not None and position > last:
            break
        times[plain(name)] = times.get(plain(name), 0) + 1
        if times[plain(name)] > 1 and f"{plain(name)}#{times[plain(name)]}" in known:
            what = known[f"{plain(name)}#{times[plain(name)]}"]
        else:
            what = known.get(plain(name))
        if what is None and across and name.strip():
            bare, note = across_name(name)
            measure = ""
            # Engine 11: "Number of children FYE 2024" or "2024 Rate per 1,000": a measure's
            # words (or one of its spellings) before or after the period.
            for key, words in spec["periods_across"].get("measures", {}).items():
                if found := measure_words(bare, words):
                    measure, bare = f"{key}:", found
                    break
            try:
                what = f"across:{measure}{period(bare, across)}"
                notes[what] = note
            except ValueError:
                pass
        if what is None and any(pattern.fullmatch(plain(name)) for pattern in patterns):
            what = "ignore"
        if what is None:
            if plain(name):
                reading.unknown_columns.append(name)
        elif what != "ignore":
            if what in columns:
                raise ReadError(f"Two columns are {what}")
            columns[what] = position
    if "area" in spec and "area" not in columns and spec["area"].get("unnamed"):
        rows = list(rows)
        columns["area"] = unnamed_area(header, rows, spellings)
    if across:
        if not any(c.startswith("across:") for c in columns):
            raise ReadError("No column is a period")
        for only in spec["periods_across"].get("measures") or [next(iter(spec["measures"]))]:
            if not spec["periods_across"].get("measures") or any(
                c.startswith(f"across:{only}:") for c in columns
            ):
                columns |= {f"measure:{only}": -1}  # read per period in `iterate`
    for item in spec["measures"]:
        if f"measure:{item}" not in columns and not spec["measures"][item].get("optional"):
            reading.problems.append(f"Missing column: {spec['measures'][item]['names'][0]}")
    if reading.problems and not any(c.startswith("measure:") for c in columns):
        raise ReadError("None of the measures' columns is there")
    columns |= {f"note:{c}": n for c, n in notes.items() if n}  # not positions: notes
    for values in iterate(rows, columns, spec, spellings, reading, (place or {}).get("line", 0)):
        reading.values.extend(values)
    return reading


def iterate(rows, columns, spec, spellings, reading, header_line=0) -> Iterator[list[Value]]:
    """`header_line` is the header's line in the sheet, counted from 1, for `each_row` tables."""
    marks = spec.get("engine_is", MARKS_FROM) >= MARKS_FROM  # engine 13: "[a]", "<4", "2025 [n]"
    area_spec, period_spec = spec.get("area"), spec.get("period")
    rule = spec.get("lgbf_year", "same")
    each_row = spec.get("each_row", False)
    across = spec.get("periods_across", {}).get("kind")
    unknown: dict[str, set[str]] = {}
    seen: dict[tuple, tuple] = {}
    for line, row in enumerate(rows, header_line + 1):

        def get(what: str, row=row) -> str:
            return row[columns[what]] if what in columns and columns[what] < len(row) else ""

        if not any(row):
            continue
        if area_spec:
            raw, flag = get("area"), get("area:flag")
            if raw and area_spec.get("drop_notes"):
                # Engine 11: "Angus (c-n)", "Moray *" or "Moray2": the notes change every year.
                notes = r"\([^)]*\)|\*+|(?<=[a-z])\s*\d{1,2}$"
                raw = " ".join(re.sub(notes, " ", raw.strip()).split())
            if not raw and not flag:
                continue  # notes below the table
            scotland = {plain(w) for w in area_spec.get("scotland", [])}
            # Engine 11: Scotland's line may have no code, only its name in the flag's column.
            if plain(raw or flag) in scotland:
                area, area_type, code = "Scotland", areas.SCOTLAND, "S92000003"
            elif raw:
                area, area_type, code = areas.find(raw, area_spec.get("by", "name"), spellings)
            else:
                area, area_type, code = f"Not known ({flag})", areas.OTHER, ""
            if area_spec.get("only") == "scotland" and not code.startswith("S"):
                continue  # engine 11: a UK-wide table's other countries
        else:
            area, area_type, code = "Scotland", areas.SCOTLAND, "S92000003"
        if period_spec:
            raw = get("period")
            if raw.strip() in period_spec.get("blank", []):
                continue  # engine 11: a form's unfilled year ("0")
            kind, year_rule = period_spec["kind"], rule
            raw, line_note = period_note(raw) if marks else (raw, "")
            try:
                found = period(raw, kind)
            except ValueError:
                # Engine 11: `also`, a second kind among the first, with its own LGBF year rule:
                # PHS's latest calendar year (provisional) beside financial years.
                also = period_spec.get("also")
                try:
                    if not also:
                        raise
                    kind, year_rule = also["kind"], also.get("lgbf_year", "none")
                    found = period(raw, kind)
                except ValueError:
                    if not raw:
                        continue
                    raise ReadError(f"Can't read the period {raw[:30]!r}") from None
            year = lgbf_year(found, kind, year_rule)
        elif across:
            found = year = ""  # each column's own, below
        else:
            found, year = spec["period_is"], spec.get("year_is", "")
        dims, skipped = {}, False
        # Engine 11: a line naming none of the `needed` breakdowns is a form's total line.
        needed = [key for key, item in spec.get("dims", {}).items() if item.get("needed")]
        if needed and not any(plain(get(f"dim:{key}")) for key in needed):
            continue
        for key, item in spec.get("dims", {}).items():
            if plain(get(f"dim:{key}")) in {plain(w) for w in item.get("skip", [])}:
                skipped = True  # engine 11: a template's unfilled line ("Please select ...")
            if "is" in item:
                dims[key] = item["is"]  # the file's own
                continue
            if not item["names"]:
                continue  # given by the measures' own `dims`
            raw = get(f"dim:{key}")
            value = dim_value(raw, item)
            if value is None:
                unknown.setdefault(key, set()).add(raw)
                value = raw
            if flag := get(f"dim:{key}:flag"):
                value = value if value else flag
            dims[key] = value
        if skipped:
            continue
        out = []
        reads = [(k, item, f"measure:{k}", found, year) for k, item in spec["measures"].items()]
        if across:
            reads = []
            for column in columns:
                if not column.startswith("across:"):
                    continue
                key, _, found_ = column[7:].rpartition(":")
                key = key or next(iter(spec["measures"]))
                item = spec["measures"][key]
                reads.append((key, item, column, found_, lgbf_year(found_, across, rule)))
            noted = {c[5:]: n for c, n in columns.items() if c.startswith("note:")}
        for key, item, column, found, year in reads:
            if column not in columns:
                continue
            raw = get(column)
            raw = "" if raw.upper() == "NULL" else raw  # a database's empty, written out
            unit = item.get("unit", "count")
            flag = get(f"measure:{key}:flag")
            value, text = (None, raw) if unit in ("text", "date") else (number(raw), "")
            if value is None and unit not in ("text", "date") and raw:
                if raw.casefold() in SYMBOLS or (marks and MARK.match(raw.strip())):
                    flag = flag or raw
                else:
                    text = raw
            if across and not flag and (value is not None or text):
                flag = noted.get(column, "")  # the column's [p] or [r], below the cell's own
            if period_spec and not flag and (value is not None or text):
                flag = line_note  # engine 13: the period's own note ("2025-2026 [n]")
            if flag and flag.casefold() in ("z", ":"):
                value = None  # PHS writes 0 for "not applicable"
            if value is None and not text and not flag and not raw:
                continue
            measure_dims = {**dims, **item.get("dims", {})}
            if each_row:
                # A list, such as a log of corrections: each line is its own record, repeats too.
                measure_dims["line"] = str(line)
            item_ = Value(area, area_type, code, found, year, item.get("measure", key),
                          measure_dims, value, text, flag)  # fmt: skip
            if item_.key in seen:
                # Engine 11: a line the publisher repeated word for word is one line. Two that
                # differ can't both be right, so the file is refused.
                if seen[item_.key] != (value, text, flag):
                    raise ReadError(f"Two figures for {area}, {found}, {item_.measure}")
                continue
            seen[item_.key] = (value, text, flag)
            out.append(item_)
        yield out
    reading.unknown_values = {k: sorted(v)[:20] for k, v in unknown.items() if v}


# The pack's shape. Packs are data only: nothing here is ever run as code.

ID = re.compile(r"^[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)?$")
KEY = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
NAME = re.compile(r"^[^\x00-\x1f<>]{1,200}$")
TEXT = re.compile(r"^[^\x00-\x08\x0b-\x1f<>]{0,2000}$")


class ShapeError(ValueError):
    pass


def validate(tables) -> None:
    """Raise ShapeError unless a pack's `tables` have exactly the allowed shape."""

    def need(ok, message):
        if not ok:
            raise ShapeError(message)

    def obj(value, where, allowed, required=()):
        need(isinstance(value, dict), f"{where} must be an object")
        need(
            set(value) <= set(allowed),
            f"{where} has unknown parts: {sorted(set(value) - set(allowed))}",
        )
        need(set(required) <= set(value), f"{where} lacks {sorted(set(required) - set(value))}")
        return value

    def names(value, where, limit=50, pattern=NAME):
        need(isinstance(value, list) and len(value) <= limit, f"{where} must be a short list")
        for item in value:
            need(
                isinstance(item, str) and pattern.match(item),
                f"{where}: {str(item)[:40]!r} isn't allowed",
            )

    def text(value, where, pattern=TEXT):
        need(isinstance(value, str) and pattern.match(value), f"{where} isn't allowed text")

    need(isinstance(tables, dict) and 0 < len(tables) <= 200, "tables must list 1 to 200 tables")
    for key, spec in list(tables.items()):
        if isinstance(spec, dict) and "earlier" in spec:
            # Engine 11: a family's earlier files in other layouts, each checked as a table.
            here = f"tables.{key}.earlier"
            need(isinstance(spec["earlier"], list) and 0 < len(spec["earlier"]) <= 5,
                 f"{here} must list 1 to 5 layouts")  # fmt: skip
            need("family" in spec, f"{here} needs a family")
            ends = []
            for n, item in enumerate(spec["earlier"]):
                obj(item, f"{here}.{n}", LAYOUT | {"to"}, {"to"})
                text(item["to"], f"{here}.{n}.to", re.compile(r"^(19|20)\d\d(0[1-9]|1[0-2])?$"))
                ends.append(item["to"])
                merged = layout_of(spec, item)
                need(set(merged["measures"]) == set(spec["measures"]),
                     f"{here}.{n}: the same measures as the table")  # fmt: skip
                validate({key: merged})
            need(ends == sorted(set(ends)), f"{here}: layouts in order of their ends")
            spec = {k: v for k, v in spec.items() if k != "earlier"}
        here = f"tables.{key}"
        need(isinstance(key, str) and ID.match(key), f"{here}: bad id")
        parts = {"title", "about", "files", "sheet", "member", "area", "period", "period_is",
                 "year_is", "lgbf_year", "dims", "measures", "measure_titles",
                 "ignore", "each_row", "period_of_file", "periods_across",
                 "header_lines", "section", "areas_across", "family", "earlier",
                 "blocks", "answers", "ends_at_column"}  # fmt: skip
        obj(spec, here, parts, {"title", "about", "files", "measures"})
        need(spec.get("each_row", False) in (True, False), f"{here}.each_row must be true or false")
        need(
            not spec.get("each_row") or "line" not in spec.get("dims", {}),
            f"{here}: each_row adds the breakdown line itself",
        )
        text(spec["title"], f"{here}.title", NAME)
        text(spec["about"], f"{here}.about")
        names(spec["files"], f"{here}.files", 40, KEY)  # 32 councils
        need(spec["files"], f"{here}.files is empty")
        names(spec.get("sheet", []), f"{here}.sheet")
        names(spec.get("ignore", []), f"{here}.ignore", 500)
        if "member" in spec:
            found = spec["member"]
            found = [found] if isinstance(found, str) else found
            need(isinstance(found, list) and 0 < len(found) <= 5, f"{here}.member: 1 to 5 names")
            for item in found:
                text(item, f"{here}.member", re.compile(r"^[\w .\-]{1,100}$"))
        if "area" in spec:
            obj(spec["area"], f"{here}.area",
                {"names", "by", "flag", "scotland", "only", "unnamed", "drop_notes", "files"},
                {"names"})  # fmt: skip
            if "files" in spec["area"]:
                given = obj(spec["area"]["files"], f"{here}.area.files",
                            set(spec["area"]["files"]))  # fmt: skip
                need(0 < len(given) <= 100 and not spec["area"]["names"],
                     f"{here}.area.files: 1 to 100 files, and no names")  # fmt: skip
                for key, area in given.items():
                    text(key, f"{here}.area.files", NAME)
                    text(area, f"{here}.area.files.{key}", NAME)
            need(spec["area"].get("drop_notes", False) in (True, False),
                 f"{here}.area.drop_notes")  # fmt: skip
            need(spec["area"].get("unnamed", False) in (True, False),
                 f"{here}.area.unnamed must be true or false")  # fmt: skip
            need(spec["area"].get("only", "scotland") == "scotland", f"{here}.area.only: scotland")
            names(spec["area"]["names"], f"{here}.area.names")
            names(spec["area"].get("scotland", []), f"{here}.area.scotland", 5)
            names(spec["area"].get("flag", []), f"{here}.area.flag")
            need(
                spec["area"].get("by", "name") in ("name", "code"),
                f"{here}.area.by must be name or code",
            )
        if "blocks" in spec:
            item = obj(spec["blocks"], f"{here}.blocks",
                       {"years", "measures", "groups", "kind", "spellings"},
                       {"years", "measures", "kind"})  # fmt: skip
            for wrong, right in obj(item.get("spellings", {}), f"{here}.blocks.spellings",
                                    set(item.get("spellings", {}))).items():  # fmt: skip
                text(wrong, f"{here}.blocks.spellings", NAME)
                need(is_period(right, item["kind"]), f"{here}.blocks.spellings: {right!r}")
            for part in ("years", "measures", "groups"):
                need(item.get(part, 0) in range(-3, 4), f"{here}.blocks.{part}: -3 to 3")
            need(item["kind"] in PERIODS, f"{here}.blocks.kind is unknown")
            need("area" in spec and spec["area"]["names"], f"{here}.blocks: the area column's name")
            need(not {"period", "periods_across", "areas_across", "period_of_file"} & set(spec),
                 f"{here}.blocks: the years come from the blocks")  # fmt: skip
        names(spec.get("ends_at_column", []), f"{here}.ends_at_column")
        if "answers" in spec:
            item = obj(spec["answers"], f"{here}.answers", {"label", "across", "kind", "skip"},
                       {"label", "across"})  # fmt: skip
            names(item["label"], f"{here}.answers.label")
            names(item.get("skip", []), f"{here}.answers.skip")
            need(item["label"] and spec.get("area", {}).get("names"),
                 f"{here}.answers: the area and label columns' names")  # fmt: skip
            need(not {"periods_across", "areas_across", "blocks"} & set(spec),
                 f"{here}.answers: not with other layouts")  # fmt: skip
            if item["across"] == "period":
                need(item.get("kind") in PERIODS, f"{here}.answers.kind is unknown")
                need(not {"period", "period_of_file", "period_is"} & set(spec),
                     f"{here}.answers: the years are the columns")  # fmt: skip
            else:
                need(item["across"] in spec.get("dims", {}) and "kind" not in item
                     and not spec["dims"][item["across"]]["names"],
                     f"{here}.answers.across: a breakdown with no names, or period")  # fmt: skip
        if "family" in spec:
            item = obj(spec["family"], f"{here}.family", {"read", "from", "to", "months"},
                       {"read"})  # fmt: skip
            months = item.get("months", [])
            need(isinstance(months, list) and len(months) <= 12
                 and all(m in range(1, 13) for m in months if isinstance(m, int))
                 and all(isinstance(m, int) and not isinstance(m, bool) for m in months),
                 f"{here}.family.months: month numbers, 1 to 12")  # fmt: skip
            need(item["read"] in ("each", "newest"), f"{here}.family.read: each or newest")
            for end in ("from", "to"):
                if end in item:
                    text(
                        item[end],
                        f"{here}.family.{end}",
                        re.compile(r"^(19|20)\d\d(0[1-9]|1[0-2])?$"),
                    )
            need(item["read"] != "each" or "period_of_file" in spec,
                 f"{here}.family: each needs period_of_file")  # fmt: skip
        if "areas_across" in spec:
            item = obj(spec["areas_across"], f"{here}.areas_across",
                       {"label", "until_blank", "unnamed_label", "ends_at"}, set())  # fmt: skip
            names(item.get("ends_at", []), f"{here}.areas_across.ends_at", 5)
            need(item.get("unnamed_label", False) in (True, False),
                 f"{here}.areas_across.unnamed_label")  # fmt: skip
            need(not (item.get("label") and item.get("unnamed_label")),
                 f"{here}.areas_across: label or unnamed_label")  # fmt: skip
            need(item.get("label") or item.get("unnamed_label") or len(spec["measures"]) == 1,
                 f"{here}.areas_across: one measure, unless a column names them")  # fmt: skip
            need(
                item.get("until_blank", False) in (True, False), f"{here}.areas_across.until_blank"
            )
            names(item.get("label", []), f"{here}.areas_across.label", 5)
            need("area" in spec and "periods_across" not in spec,
                 f"{here}.areas_across: needs area rules, and periods in a column")  # fmt: skip
        if "section" in spec:
            item = obj(spec["section"], f"{here}.section", {"from", "to"}, set())
            need(item.get("from") or item.get("to"), f"{here}.section: from or to")
            for part in ("from", "to"):
                if part in item:
                    text(item[part], f"{here}.section.{part}", NAME)
                    need(plain(item[part]), f"{here}.section.{part} has no words")
        ways = [w for w in ("period", "period_is", "period_of_file", "periods_across") if w in spec]
        need(len(ways) <= 1, f"{here}: give the period one way, not {ways}")
        if "period" in spec:
            obj(spec["period"], f"{here}.period", {"names", "kind", "also", "blank"},
                {"names", "kind"})  # fmt: skip
            names(spec["period"]["names"], f"{here}.period.names")
            names(spec["period"].get("blank", []), f"{here}.period.blank", 5)
            need(spec["period"]["kind"] in PERIODS, f"{here}.period.kind is unknown")
            if "also" in spec["period"]:
                also = obj(spec["period"]["also"], f"{here}.period.also", {"kind", "lgbf_year"},
                           {"kind"})  # fmt: skip
                need(also["kind"] in PERIODS and also["kind"] != spec["period"]["kind"],
                     f"{here}.period.also: another known kind")  # fmt: skip
                need(also.get("lgbf_year", "none") in YEAR_RULES,
                     f"{here}.period.also.lgbf_year is unknown")  # fmt: skip
        elif "period_of_file" in spec:
            # The period each file covers, as its publisher's title states it.
            item = obj(spec["period_of_file"], f"{here}.period_of_file", {"kind", "files"},
                       {"kind"})  # fmt: skip
            need(item["kind"] in PERIODS, f"{here}.period_of_file.kind is unknown")
            each = "family" in spec
            # Engine 11: a family read "each" takes every file's period from its own key, and
            # engine 12 the newest file's too.
            need(each != ("files" in item), f"{here}.period_of_file: files, or a family")
            if "files" in item:
                files = obj(item["files"], f"{here}.period_of_file.files", set(spec["files"]))
                need(set(files) == set(spec["files"]),
                     f"{here}.period_of_file: a period for each file")  # fmt: skip
                for value in files.values():
                    text(value, f"{here}.period_of_file.files", re.compile(r"^[\d-]{4,10}$"))
        elif "periods_across" in spec:
            # Periods as the columns' names, one measure: such as tonnes by category and year.
            # Engine 11: `measures`, each measure's words before the period, for several measures.
            item = obj(spec["periods_across"], f"{here}.periods_across", {"kind", "measures"},
                       {"kind"})  # fmt: skip
            need(item["kind"] in PERIODS, f"{here}.periods_across.kind is unknown")
            words = obj(item.get("measures", {}), f"{here}.periods_across.measures",
                        set(spec["measures"]))  # fmt: skip
            for value in words.values():
                for spelling in [value] if isinstance(value, str) else value:
                    text(spelling, f"{here}.periods_across.measures", NAME)
                    need(plain(spelling), f"{here}.periods_across.measures has no words")
                need(isinstance(value, str) or 0 < len(value) <= 5,
                     f"{here}.periods_across.measures: a name or up to 5")  # fmt: skip
            need(
                len(spec["measures"]) == 1 or set(words) == set(spec["measures"]),
                f"{here}.periods_across: one measure, or the words of each",
            )
        elif "blocks" not in spec and spec.get("answers", {}).get("across") != "period":
            text(spec.get("period_is", ""), f"{here}.period_is", re.compile(r"^[\d-]{4,10}$"))
        need(spec.get("header_lines", 1) in (1, 2), f"{here}.header_lines must be 1 or 2")
        need(spec.get("lgbf_year", "same") in YEAR_RULES, f"{here}.lgbf_year is unknown")
        dims = obj(spec.get("dims", {}), f"{here}.dims", set(spec.get("dims", {})))
        for dim, item in dims.items():
            where = f"{here}.dims.{dim}"
            need(KEY.match(dim), f"{where}: bad id")
            # Engine 11: `first`, the value shown first where there's no total (4G, not 2G).
            obj(item, where,
                {"title", "names", "flag", "values", "totals", "first", "files", "parts", "skip",
                 "needed"},
                {"title", "names"})  # fmt: skip
            if "parts" in item:
                given = obj(item["parts"], f"{where}.parts", set(item.get("values", {})))
                need(0 < len(given) <= 20 and not item["names"],
                     f"{where}.parts: 1 to 20 values, and no names")  # fmt: skip
                need(sum("parts" in other for other in dims.values()) == 1,
                     f"{here}: only one breakdown may be given by parts")  # fmt: skip
                for value, part in given.items():
                    obj(part, f"{where}.parts.{value}", {"sheet", "from", "to"}, set())
                    need(part, f"{where}.parts.{value}: a sheet, or from or to")
                    for word in ("sheet", "from", "to"):
                        if word in part:
                            text(part[word], f"{where}.parts.{value}.{word}", NAME)
                            need(plain(part[word]), f"{where}.parts.{value}.{word} has no words")
            if "files" in item:
                given = obj(item["files"], f"{where}.files", set(spec["files"]))
                need(set(given) == set(spec["files"]) and not item["names"],
                     f"{where}.files: a value for each file, and no names")  # fmt: skip
                need(set(given.values()) <= set(item.get("values", {})),
                     f"{where}.files: values must be the breakdown's values")  # fmt: skip
            text(item["title"], f"{where}.title", NAME)
            names(item["names"], f"{where}.names")
            names(item.get("flag", []), f"{where}.flag")
            values = obj(item.get("values", {}), f"{where}.values", set(item.get("values", {})))
            need(len(values) <= 1000, f"{where}.values: too many")
            for value, spellings in values.items():
                text(value, f"{where}.values", NAME)
                names(spellings, f"{where}.values.{value}")
            names(item.get("totals", []), f"{where}.totals")
            names(item.get("skip", []), f"{where}.skip")
            needed = item.get("needed", False)
            need(needed in (True, False) and not (needed and not item["names"]),
                 f"{where}.needed: true or false, for a breakdown read from a column")  # fmt: skip
            need(
                not values or set(item.get("totals", [])) <= set(values),
                f"{where}.totals must be values",
            )
            need(
                not item.get("first") or not values or item["first"] in values,
                f"{where}.first must be a value",
            )
        measures = spec["measures"]
        need(
            isinstance(measures, dict) and 0 < len(measures) <= 1000, f"{here}.measures: 1 to 1,000"
        )
        for column, item in measures.items():
            where = f"{here}.measures.{column}"
            need(isinstance(column, str) and ID.match(column), f"{where}: bad id")
            obj(
                item,
                where,
                {"title", "names", "flag", "unit", "measure", "dims", "optional", "occurrence"},
                {"title", "names"},
            )
            text(item["title"], f"{where}.title", NAME)
            names(item["names"], f"{where}.names")
            plain_across = "areas_across" in spec and not (
                spec["areas_across"].get("label") or spec["areas_across"].get("unnamed_label")
            )
            need(item["names"] or "periods_across" in spec or plain_across,
                 f"{where}.names is empty")  # fmt: skip
            names(item.get("flag", []), f"{where}.flag")
            need(item.get("unit", "count") in UNITS, f"{where}.unit is unknown")
            need(ID.match(str(item.get("measure", column))), f"{where}.measure: bad id")
            for dim, value in obj(item.get("dims", {}), f"{where}.dims", set(dims)).items():
                values = dims[dim].get("values")
                need(not values or value in values, f"{where}.dims.{dim}: unknown value")
            need(item.get("occurrence", 1) in range(1, 10), f"{where}.occurrence must be 1 to 9")
            need(
                item.get("optional", False) in (True, False),
                f"{where}.optional must be true or false",
            )
        titles = obj(
            spec.get("measure_titles", {}),
            f"{here}.measure_titles",
            set(spec.get("measure_titles", {})),
        )
        for value in titles.values():
            text(value, f"{here}.measure_titles", NAME)


def dim_value(raw: str, item: dict) -> str | None:
    """A breakdown's own id for what the file says, or None if the rules list values and lack it."""
    values = item.get("values")
    if not values:
        return raw
    text = plain(raw)
    for key, spellings in values.items():
        if text in {plain(s) for s in spellings} or text == plain(key):
            return key
    return None
