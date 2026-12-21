"""Read council spending from the Local Financial Returns, by the LFR rule pack.

The pack (`packs/lfr/<number>.json`) gives every service and line a lasting id and lists the
names it has had, so a renamed or moved line is still the same line. Names are matched after
`plain`, by the whole heading: "roads > maintenance > other" isn't "tourism > other".
Anything the pack doesn't know is reported, never guessed.

Shape of a pack, besides the parts all packs have:
- `lines`: main lines shared by the service returns. Each return adds its own.
- `returns.<code>`: `across` says what the columns are, "services" or "lines" (the capital
  return is the other way round); `start` and `stop` are words that begin and end the part
  to read; `services`, `lines` and `ignore` hold names.
- A service or line: `title`, `names`, `unit` (thousands of pounds unless given), `total_of`
  (ids it should equal the sum of), `sum_of` (ids to add up in years it wasn't asked for).
- `total_except` (engine 3): years when it can't be checked, as some parts weren't asked for.
- `memo` (engine 3): a side column, not in any total, whose own totals often don't add up.
- `returns.<code>.caveat` (engine 3): the publisher's own warning, shown beside the figures.
- `returns.<code>.known_differences` (engine 3): by year, what `check` finds in the publisher's
  own file, word for word. If a figure in one changes, it's no longer known and is found again.
- `returns.<code>.subheadings` (engine 3): headings to read past, because they repeat inside
  bigger sections, whose own heading is the one that tells their lines apart.
- Engine 4: a row of "n/a" (in a year's checks) is no heading, so the lines below it keep their
  columns.
  `returns.<code>.headings`: names that head a section when their row has no figures, though a
  line of the same name (the section's total) has them.
  `returns.<code>.bodies`: for a return whose sheets aren't councils' (pension funds), each
  body's name and its sheets' names. Their figures are stored under the body's name.
  `returns.<code>.within`: a body whose sheet, where its parts' sheets are there too, covers
  them all (2017-18 Aberdeen City's funds), so it is left out of the sum checked against Scotland.
  A service's `unit` (engine 4) is used for its column in place of the line's.
  `returns.<code>.subtotals`: "section > line" names that come again below as a subtotal of
  that one line, whose second figure is skipped.
  `returns.<code>.repeats`: headings repeated above each block keep the wider ones above them.
  `returns.<code>.units`: read a column headed only "£ thousands", whose plain name is "thousands".
- `sections` are headings even with a figure beside them. `last_year` starts the headings of
  figures that repeat the year before, which are only used as evidence.
- `adjustments`: lines to add or take away in some years to make them comparable with now.
  From engine 3 they can apply to some `services` only, or to all `except` some.
- `costs`: the lines that add up to each of the LGBF's costs, by indicator code.
- `breaks`: where a figure can't be compared with the years before, and why.
"""

import gzip
import io
import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import cached_property

import openpyxl

from .lfr_sheet import clean, figures, is_number, plain

PLAIN = re.compile(r"^[a-z0-9]+(?: (?:> )?[a-z0-9]+)*$")
ID = re.compile(r"^[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)?$")
YEAR = re.compile(r"^20\d\d-\d\d$")
RETURN = re.compile(r"^[a-z0-9]{2,10}$")
UNITS = ("thousand", "pounds", "count")
TOTALS = ("Councils", "Scotland")  # sheets that add up the councils
ROUNDING = 3  # thousands: every figure is rounded before it's added up


class PackShapeError(Exception):
    pass


def validate(data: dict) -> None:
    """Raise PackShapeError unless the LFR's own parts have exactly the allowed shape."""

    def need(ok, message):
        if not ok:
            raise PackShapeError(message)

    def keys(value, allowed, required, where):
        need(isinstance(value, dict), f"{where} must be an object")
        need(set(value) <= set(allowed), f"{where} has unknown parts")
        need(set(required) <= set(value), f"{where} lacks a part")

    def texts(value, where, pattern, limit=100):
        need(isinstance(value, list) and len(value) <= limit, f"{where} must be a short list")
        for item in value:
            ok = isinstance(item, str) and len(item) <= 400 and pattern.match(item)
            need(ok, f"{where}: {str(item)[:60]!r} isn't allowed")

    def prose(value, where):
        need(isinstance(value, str) and 0 < len(value) <= 500, f"{where} must be short text")

    def specs(value, where):
        need(isinstance(value, dict) and len(value) <= 300, f"{where} must be an object")
        for key, spec in value.items():
            here = f"{where}.{key}"
            need(ID.match(key), f"{here} isn't an allowed id")
            parts = ("title", "names", "unit", "total_of", "sum_of", "total_except", "memo")
            keys(spec, parts, ("title", "names"), here)
            prose(spec["title"], here)
            texts(spec["names"], here, PLAIN)
            texts(spec.get("total_of", []), here, ID)
            texts(spec.get("sum_of", []), here, ID)
            texts(spec.get("total_except", []), here, YEAR)
            need(spec.get("memo", False) in (True, False), f"{here}.memo must be true or false")
            need(spec.get("unit", "thousand") in UNITS, f"{here} has an unknown unit")

    specs(data["lines"], "lines")
    texts(data["last_year"], "last_year", PLAIN)
    texts(data["sections"], "sections", PLAIN)
    need(isinstance(data["returns"], dict) and data["returns"], "returns must be an object")
    for code, spec in data["returns"].items():
        need(RETURN.match(code), "A return has an unknown code")
        parts = ("title", "across", "start", "stop", "services", "lines", "ignore", "common")
        parts += ("caveat", "subheadings", "known_differences", "units", "headings", "repeats")
        parts += ("subtotals", "bodies", "within")
        keys(spec, parts, ("title", "across", "services", "lines", "ignore", "common"), code)
        prose(spec["title"], code)
        prose(spec.get("caveat", "-"), f"{code}.caveat")
        need(spec["across"] in ("services", "lines"), f"{code}.across is unknown")
        need(isinstance(spec["common"], bool), f"{code}.common must be true or false")
        known = spec.get("known_differences", {})
        need(isinstance(known, dict), f"{code}.known_differences must be an object")
        texts(list(known), f"{code}.known_differences", YEAR)
        for items in known.values():
            need(isinstance(items, list) and len(items) <= 100, f"{code}: too many differences")
            for item in items:
                prose(item, f"{code}.known_differences")
        texts(spec.get("subheadings", []), f"{code}.subheadings", PLAIN)
        texts(spec.get("headings", []), f"{code}.headings", PLAIN)
        texts(spec.get("subtotals", []), f"{code}.subtotals", PLAIN)
        for body, names in spec.get("bodies", {}).items():
            need(isinstance(body, str) and 0 < len(body) <= 60, f"{code}.bodies has a bad name")
            texts(names, f"{code}.bodies", PLAIN)
        for body, parts_ in spec.get("within", {}).items():
            need(body in spec.get("bodies", {}), f"{code}.within names an unknown body")
            need(set(parts_) <= set(spec.get("bodies", {})), f"{code}.within names an unknown body")
        texts([spec[k] for k in ("start", "stop") if k in spec], code, PLAIN)
        specs(spec["services"], f"{code}.services")
        specs(spec["lines"], f"{code}.lines")
        keys(spec["ignore"], ("services", "lines"), ("services", "lines"), f"{code}.ignore")
        texts(spec["ignore"]["services"], f"{code}.ignore", PLAIN)
        texts(spec["ignore"]["lines"], f"{code}.ignore", PLAIN)
        rules = Rules(data, code)
        for kind in ("services", "lines"):
            for key, item in getattr(rules, kind).items():
                for other in item.get("total_of", []) + item.get("sum_of", []):
                    need(other in getattr(rules, kind), f"{code}.{key} adds up unknown {other}")
            claimed = [n for item in getattr(rules, kind).values() for n in item["names"]]
            claimed += spec["ignore"][kind]
            need(len(claimed) == len(set(claimed)), f"{code}: two {kind} share a name")
    need(isinstance(data["adjustments"], list), "adjustments must be a list")
    for item in data["adjustments"]:
        needed = ("line", "years", "add", "why")
        keys(item, (*needed, "services", "except"), needed, "adjustments")
        for name in ("services", "except"):
            texts(item.get(name, []), f"adjustments.{name}", ID)
            known = {key for spec in data["returns"].values() for key in spec["services"]}
            need(set(item.get(name, [])) <= known, "An adjustment names an unknown service")
        need(item["line"] in data["lines"], "An adjustment is for an unknown line")
        texts(item["years"], "adjustments.years", YEAR)
        need(isinstance(item["add"], dict), "adjustments.add must be an object")
        for key, sign in item["add"].items():
            need(key in data["lines"] and sign in (1, -1), "An adjustment adds something unknown")
        prose(item["why"], "adjustments.why")
    need(isinstance(data["breaks"], list), "breaks must be a list")
    for item in data["breaks"]:
        keys(item, ("return", "service", "line", "year", "why"), ("return", "year", "why"), "break")
        need(item["return"] in data["returns"], "A break is for an unknown return")
        rules = Rules(data, item["return"])
        need("service" in item or "line" in item, "A break needs a service or line")
        need(item.get("service") in {None, *rules.services}, "A break is for an unknown service")
        need(item.get("line") in {None, *rules.lines}, "A break is for an unknown line")
        texts([item["year"]], "break", YEAR)
        prose(item["why"], "break")
    need(isinstance(data["costs"], dict) and len(data["costs"]) <= 100, "costs must be an object")
    parts = ("return", "service", "line", "sign")
    for code, terms in data["costs"].items():
        need(re.fullmatch(r"[A-Z&]{2,8}\d{1,3}[a-z]?", code), "costs has an unknown indicator")
        need(isinstance(terms, list) and 0 < len(terms) <= 30, f"costs.{code} must be a list")
        for term in terms:
            keys(term, parts, parts, f"costs.{code}")
            need(term["return"] in data["returns"], f"costs.{code} has an unknown return")
            rules = Rules(data, term["return"])
            need(term["service"] in rules.services, f"costs.{code} has an unknown service")
            need(term["line"] in rules.lines, f"costs.{code} has an unknown line")
            need(term["sign"] in (1, -1), f"costs.{code} must add or take away")


class Rules:
    """One return's rules from a pack."""

    def __init__(self, pack: dict, code: str):
        self.pack, self.code, self.spec = pack, code, pack["returns"][code]
        self.services = self.spec["services"]
        self.lines = {**(pack["lines"] if self.spec["common"] else {}), **self.spec["lines"]}

    @cached_property
    def by_name(self) -> dict[str, dict[str, str]]:
        found = {}
        for kind in ("services", "lines"):
            found[kind] = {name: "" for name in self.spec["ignore"][kind]}
            for key, item in getattr(self, kind).items():
                found[kind] |= dict.fromkeys(item["names"], key)
        return found

    def find(self, kind: str, headings: list[str]) -> str | None:
        """The id for these headings, "" to ignore them, or None if the pack doesn't know them.

        The whole heading is tried first, then without its widest parts, so the pack only
        spells out a heading where the last words alone could mean two things.
        """
        names = [name for name in map(plain, headings) if name]
        for start in range(len(names)):
            key = self.by_name[kind].get(" > ".join(names[start:]))
            if key is not None:
                return key
        return None

    def is_line(self, name: str) -> bool:
        """Whether this is the name of a row we know, so one left blank isn't a heading."""
        if name in self.spec.get("subheadings", ()):
            return True
        if name in self.spec.get("headings", ()):
            return False
        kind = "lines" if self.spec["across"] == "services" else "services"
        return any(
            known.split(" > ")[-1] == name
            for known, key in self.by_name[kind].items()
            if key or " > " not in known
        )


@dataclass
class Amount:
    value: float
    comparable: float  # as if the year used today's form
    row: int
    column: int


@dataclass
class Reading:
    """What one workbook says, by council, service and line."""

    amounts: dict[tuple[str, str, str], Amount] = field(default_factory=dict)
    last_year: dict[tuple[str, str, str], float] = field(default_factory=dict)
    totals: dict[tuple[str, str, str], float] = field(default_factory=dict)
    # Names the pack lacks that have figures, and how many. Councils type notes beside zeros.
    unknown: dict[tuple[str, str], int] = field(default_factory=lambda: defaultdict(int))
    # Their figures, by council and the service or line they're beside, and their own spelling.
    strange: dict[tuple[str, str], dict] = field(default_factory=lambda: defaultdict(dict))
    labels: dict[tuple[str, str], str] = field(default_factory=dict)
    # Where one is, so a person can find it: (sheet, row, column).
    places: dict[tuple[str, str], tuple[str, int, int]] = field(default_factory=dict)
    text: dict[tuple[str, str, str], str] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)

    def drop_doubtful_sums(self) -> None:
        """Our own sums may lack a part if a name wasn't recognised, so they'd be too small."""
        if self.unknown:
            self.amounts = {key: item for key, item in self.amounts.items() if item.row}


def body_names(spec: dict) -> dict[str, str]:
    """For a return whose sheets are bodies' (engine 4): each sheet's plain name and its body."""
    return {plain(n): body for body, names in spec.get("bodies", {}).items() for n in names}


def read(content: bytes, code: str, year: str, pack: dict, council_name) -> Reading:
    """Read a whole workbook. `council_name` gives the LGBF's name for a sheet, or ""."""
    rules, reading = Rules(pack, code), Reading()
    bodies = body_names(rules.spec)
    book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    found, seen = {}, set()
    for sheet in book.worksheets:
        title = " ".join(sheet.title.split())
        if title in TOTALS:
            council = title
        else:
            council = bodies.get(plain(title), "") if bodies else council_name(title)
        if council:
            if council in seen:
                reading.problems.append(f"Two sheets are for {council}")
                continue
            seen.add(council)
            found[council] = sheet
    for council, sheet in found.items():
        read_sheet(sheet.values, council, rules, year, reading)
    missing = [] if bodies else sorted(set(pack["councils"]) - seen)
    if missing:
        reading.problems.append(f"No sheet for {', '.join(missing)}")
    reading.drop_doubtful_sums()
    return reading


def council_names(pack: dict):
    """Gives the LGBF's name for a sheet's council, or "" if it isn't a council's sheet."""
    from .packs import council_name, councils

    known = councils(pack)

    def name(sheet: str) -> str:
        found = council_name(pack, sheet)
        return found if found in known else ""

    return name


def saved(pack: dict) -> Iterator[tuple[str, Reading]]:
    """Read the latest saved version of every workbook the pack covers: (its key, what it says)."""
    from bronze.models import Snapshot

    name, seen = council_names(pack), set()

    for snapshot in Snapshot.objects.filter(source__startswith="lfr_", encoding="xlsx"):
        _, year, code = snapshot.source.split("_", 2)
        if snapshot.source in seen or code not in pack["returns"]:
            continue
        seen.add(snapshot.source)
        content = gzip.decompress(snapshot.original.content)
        yield snapshot.source, read(content, code, year, pack, name)


def read_sheet(rows, council: str, rules: Rules, year: str, reading: Reading) -> None:
    down, across = ("lines", "services")
    if rules.spec["across"] == "lines":
        down, across = across, down
    values: dict[tuple[str, str], Amount] = {}
    last_year_sections = tuple(rules.pack["last_year"])
    start, stop = rules.spec.get("start", ""), rules.spec.get("stop", "")
    units, repeats = rules.spec.get("units", False), rules.spec.get("repeats", False)
    found = figures(rows, start, stop, rules.is_line, rules.pack["sections"], units, repeats)
    for figure in found:
        past = plain(figure.section).startswith(last_year_sections)
        ids = {
            across: rules.find(across, list(figure.service)),
            down: rules.find(down, [figure.section, figure.line]),
        }
        if "" in ids.values():
            continue
        if None in ids.values():
            for kind, key in ids.items():
                if key is None and not past and is_number(figure.value) and figure.value:
                    words = figure.service if kind == across else (figure.section, figure.line)
                    name = " > ".join(filter(None, map(plain, words)))
                    reading.unknown[kind, name] += 1
                    reading.labels[kind, name] = " > ".join(filter(None, map(clean, words)))[:400]
                    other = ids[down if kind == across else across]
                    if council not in TOTALS:
                        place = council, figure.row, figure.column
                        reading.places.setdefault((kind, name), place)
                    if other and council not in TOTALS:
                        reading.strange[kind, name].setdefault((council, other), figure.value)
            continue
        key = (ids["services"], ids["lines"])
        if not is_number(figure.value):
            if council not in TOTALS:
                reading.text[council, *key] = figure.value
            continue
        if past:
            if council not in TOTALS:
                reading.last_year[council, *key] = figure.value
            continue
        if key in values:
            name = " > ".join(filter(None, map(plain, (figure.section, figure.line))))
            if name in rules.spec.get("subtotals", ()):
                continue  # the same name again, for a subtotal of one line
            if abs(values[key].value - figure.value) > ROUNDING:
                reading.problems.append(f"{council}: two figures for {key[0]}, {key[1]}")
            continue
        values[key] = Amount(figure.value, figure.value, figure.row, figure.column)
    if not values:
        reading.problems.append(f"No figures found for {council}")
        return
    add_missing_sums(values, rules)
    adjust(values, rules.pack, year)
    if council in TOTALS:
        reading.totals |= {(council, *key): amount.value for key, amount in values.items()}
        return
    for key, amount in values.items():
        reading.amounts[council, *key] = amount


def add_missing_sums(values: dict, rules: Rules) -> None:
    """Add up the parts of something not asked for in one figure that year."""
    for position, kind in enumerate(("services", "lines")):
        others = {key[1 - position] for key in values}
        for key, item in getattr(rules, kind).items():
            if not item.get("sum_of") or any(found[position] == key for found in values):
                continue
            for other in others:
                pairs = [(p, other) if position == 0 else (other, p) for p in item["sum_of"]]
                parts = [values[pair] for pair in pairs if pair in values]
                if parts:
                    total = sum(part.value for part in parts)
                    target = (key, other) if position == 0 else (other, key)
                    values[target] = Amount(total, total, 0, 0)


def adjust(values: dict, pack: dict, year: str) -> None:
    for item in pack["adjustments"]:
        if year not in item["years"]:
            continue
        for (service, line), amount in values.items():
            only, left_out = item.get("services"), item.get("except", ())
            if line == item["line"] and service not in left_out and (not only or service in only):
                for other, sign in item["add"].items():
                    if (service, other) in values:
                        amount.comparable += sign * values[service, other].value


def unit(rules: Rules, service: str, line: str) -> str:
    """A column's own unit (engine 4), else its line's."""
    return rules.services[service].get("unit") or rules.lines[line].get("unit", "thousand")


def check(reading: Reading, pack: dict, code: str, year: str = "") -> list[str]:
    """Differences between the sheets' own totals and the sums of what was read."""
    rules, found = Rules(pack, code), []
    by_place: dict[str, dict] = defaultdict(dict)
    for (council, service, line), amount in reading.amounts.items():
        by_place[council][service, line] = amount.value
    money = {k for k, item in rules.lines.items() if item.get("unit", "thousand") == "thousand"}
    for council, values in by_place.items():
        for service, line in values:
            for position, kind in enumerate(("services", "lines")):
                item = getattr(rules, kind)[(service, line)[position]]
                if not item.get("total_of") or year in item.get("total_except", ()):
                    continue
                if line not in money or rules.services[service].get("memo"):
                    continue
                if unit(rules, service, line) != "thousand":
                    continue
                pairs = [(p, line) if position == 0 else (service, p) for p in item["total_of"]]
                parts = [values[pair] for pair in pairs if pair in values]
                # Some details are only asked for in total. Missing names are reported as unknown.
                if parts and abs(sum(parts) - values[service, line]) > ROUNDING:
                    found.append(
                        f"{council}: {service}, {line} is {values[service, line]:,.0f} "
                        f"but its parts add up to {sum(parts):,.0f}"
                    )
    # Scotland includes joint boards, so the councils' own total is better if there is one.
    sheet = "Councils" if any(key[0] == "Councils" for key in reading.totals) else "Scotland"
    read = {key[0] for key in reading.amounts}
    covered = {b for b, parts in rules.spec.get("within", {}).items() if read & set(parts)}
    sums: dict[tuple[str, str], float] = defaultdict(float)
    for (body, service, line), amount in reading.amounts.items():
        if body not in covered:
            sums[service, line] += amount.value
    for (place, service, line), total in reading.totals.items():
        if place == sheet and line in money and abs(sums[service, line] - total) > 20:
            found.append(
                f"{sheet}: {service}, {line} is {total:,.0f} "
                f"but the councils add up to {sums[service, line]:,.0f}"
            )
    known = rules.spec.get("known_differences", {}).get(year, ())
    return [item for item in found if item not in known]
