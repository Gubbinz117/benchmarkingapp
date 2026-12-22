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
PERIODS = {"financial", "month", "calendar", "academic", "date"}
YEAR_RULES = {"same", "year_starts", "year_ends", "none"}
HEADER_ROWS = 50
SPLIT = re.compile(r"^((?:19|20)\d\d)\s*[-/]\s*((?:19|20)?\d\d)$")
MONTH = re.compile(r"^((?:19|20)\d\d)\s*[-/]?\s*(0[1-9]|1[0-2])$")
YEAR = re.compile(r"^((?:18|19|20)\d\d)(?:\.0)?$")  # engine 9: from 1800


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
        if match := re.match(r"^((?:19|20)\d\d)-(\d\d)-\d\d", text):
            return f"{match[1]}-{match[2]}"
    elif kind == "calendar":
        if match := YEAR.match(text):
            return match[1]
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
    if kind in ("month", "date"):
        month = int(found[5:7])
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
        # Engine 11: "name#2" ignores only the second column of that name (a repeated total).
        if match := re.match(r"^(.*)#(\d)$", name):
            found[f"{plain(match[1])}#{match[2]}"] = "ignore"
        else:
            found[plain(name)] = "ignore"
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
    content: bytes, kind: str, spec: dict, spellings: dict | None = None, file: str = ""
) -> Reading:
    """Read one file by one table's rules. Raises ReadError if it can't be read at all.
    `file` is the file's key, for rules that give each file's period (`period_of_file`)."""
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
        if file not in item["files"]:
            raise ReadError(f"The rules give no period for {file or 'this file'}")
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
    sheet, line = find_header(book, spec)
    rows, lines = book[sheet], spec.get("header_lines", 1)
    return read_rows(
        header_of(rows, line, spec), rows[line + lines :], spec, spellings,
        {"sheet": sheet, "line": line + lines + skipped.get(sheet, 0)},
    )  # fmt: skip


def starts(row: list[str], words: str) -> bool:
    """The line's first words are these: "Proportion [%] of employees ..." for "Proportion"."""
    first = next((value for value in row if str(value).strip()), "")
    return f"{plain(first)} ".startswith(f"{plain(words)} ")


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
    columns: dict[str, int] = {}
    across = spec.get("periods_across", {}).get("kind")
    times: dict[str, int] = {}
    notes: dict[str, str] = {}  # engine 10: "2025 [p]" is 2025, provisional
    for position, name in enumerate(header):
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
            kind, year_rule = period_spec["kind"], rule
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
        dims = {}
        for key, item in spec.get("dims", {}).items():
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
                if raw.casefold() in SYMBOLS:
                    flag = flag or raw
                else:
                    text = raw
            if across and not flag and (value is not None or text):
                flag = noted.get(column, "")  # the column's [p] or [r], below the cell's own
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
    for key, spec in tables.items():
        here = f"tables.{key}"
        need(isinstance(key, str) and ID.match(key), f"{here}: bad id")
        parts = {"title", "about", "files", "sheet", "member", "area", "period", "period_is",
                 "year_is", "lgbf_year", "dims", "measures", "measure_titles",
                 "ignore", "each_row", "period_of_file", "periods_across",
                 "header_lines", "section"}  # fmt: skip
        obj(spec, here, parts, {"title", "about", "files", "measures"})
        need(spec.get("each_row", False) in (True, False), f"{here}.each_row must be true or false")
        need(
            not spec.get("each_row") or "line" not in spec.get("dims", {}),
            f"{here}: each_row adds the breakdown line itself",
        )
        text(spec["title"], f"{here}.title", NAME)
        text(spec["about"], f"{here}.about")
        names(spec["files"], f"{here}.files", 20, KEY)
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
                {"names", "by", "flag", "scotland", "only", "unnamed"}, {"names"})  # fmt: skip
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
            obj(spec["period"], f"{here}.period", {"names", "kind", "also"}, {"names", "kind"})
            names(spec["period"]["names"], f"{here}.period.names")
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
                       {"kind", "files"})  # fmt: skip
            need(item["kind"] in PERIODS, f"{here}.period_of_file.kind is unknown")
            files = obj(item["files"], f"{here}.period_of_file.files", set(spec["files"]))
            need(set(files) == set(spec["files"]), f"{here}.period_of_file: a period for each file")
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
        else:
            text(spec.get("period_is", ""), f"{here}.period_is", re.compile(r"^[\d-]{4,10}$"))
        need(spec.get("header_lines", 1) in (1, 2), f"{here}.header_lines must be 1 or 2")
        need(spec.get("lgbf_year", "same") in YEAR_RULES, f"{here}.lgbf_year is unknown")
        dims = obj(spec.get("dims", {}), f"{here}.dims", set(spec.get("dims", {})))
        for dim, item in dims.items():
            where = f"{here}.dims.{dim}"
            need(KEY.match(dim), f"{where}: bad id")
            # Engine 11: `first`, the value shown first where there's no total (4G, not 2G).
            obj(item, where,
                {"title", "names", "flag", "values", "totals", "first", "files", "parts"},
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
            need(item["names"] or "periods_across" in spec, f"{where}.names is empty")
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
