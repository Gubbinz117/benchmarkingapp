"""Watch the published files for changes the rule pack doesn't cover, and draft the next pack.

Used by `manage.py watch_sources` in the collector (docs/COLLECTOR.md), never by the app. For each
file, in the order they were saved, every version is compared with the last one the pack reads
fully. A renamed column or council goes in the draft only when the figures prove it: the same
councils and years hold the same values. Anything else is left for a person to decide.

What the files say is untrusted: names are cleaned (`plain`) before they go anywhere.
"""

import copy
import re
from collections import Counter
from dataclasses import dataclass, field

from bronze.ingest import fetch
from bronze.ingest import known_names as header_names
from bronze.models import Snapshot
from bronze.parse import find_table, parse

from . import packs
from .amendments import same
from .automap import known_names, normalise, resolve, to_number
from .checks import check, good_year
from .mappings import BY_SOURCE, FAIL, Mapping
from .read import MappingError, read_rows

PROVED = 0.95  # share of overlapping cells that must be the same
MIN_ROWS = 10
MIN_DIFFERENT = 3  # a column of one repeated value proves nothing
MOST_CANDIDATES = 5
CHOSEN = "Chosen by a person."


@dataclass
class Finding:
    source: str
    what: str
    evidence: str = ""
    proved: bool = True  # False: needs a person


@dataclass
class Draft:
    content: dict
    findings: list[Finding] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)  # failed tests of the finished draft
    choices: dict = field(default_factory=dict)  # (file, kind, name) -> what a person said it is
    questions: dict = field(default_factory=dict)  # what a person can settle or correct

    @property
    def ready(self) -> bool:
        return not self.problems and all(finding.proved for finding in self.findings)

    def ask(self, source: str, kind: str, name: str, label: str, options, others=(), chosen=""):
        """Something for a person to answer, or to correct if the figures already settled it."""

        def listed(names):
            return [{"id": option, "title": option} for option in names if option]

        self.questions[source, kind, name] = {
            "family": self.content["source"], "code": source, "area": BY_SOURCE[source].title,
            "kind": kind, "name": name, "label": label, "answers": [], "chosen": chosen,
            "options": listed(options), "others": listed(others),
        }  # fmt: skip

    def add(self, source: str, what: str, evidence: str = "", proved: bool = True) -> None:
        self.findings.append(Finding(source, what, evidence, proved))


@dataclass
class Table:
    columns: list[str]
    rows: list[list[str]]

    @classmethod
    def of(cls, columns, rows) -> Table:
        width = len(columns)
        return cls(columns, [[v.strip() for v in row] for row in rows if len(row) == width])


def plain(name: str, limit: int = 80) -> str:
    """A name from a file, safe in a pack, a commit and a pull request."""
    cleaned = re.sub(r"[^\w&,.'()/%# -]", " ", str(name))
    return re.sub(r"\s+", " ", cleaned).strip()[:limit].strip()


def quoted(name: str) -> str:
    return f'"{plain(name) or "(blank)"}"'


# Files


def file_name(resource: dict) -> str:
    return str(resource.get("url", "")).rsplit("/", 1)[-1]


def locate(source, resources: dict, draft: Draft) -> dict | None:
    """Find a source's file, adding a new id, title or file name to the draft."""
    rules = draft.content["files"][source.key]
    titles = {title.casefold() for title in rules["titles"]}
    names = {name.casefold() for name in rules["file_names"]}
    resource = resources.get(rules["resource_id"])
    if resource is None:
        found = [
            r
            for r in resources.values()
            if str(r.get("name", "")).casefold() in titles or file_name(r).casefold() in names
        ]
        if len(found) != 1:
            return None
        resource = found[0]
        if not re.match(r"^[0-9a-f-]{36}$", str(resource["id"])):
            return None
        rules["resource_id"] = resource["id"]
        draft.add(source.key, "The file has a new id", "Found by its title or file name.")
    for part, value, label in (
        ("titles", str(resource.get("name", "")), "title"),
        ("file_names", file_name(resource), "file name"),
    ):
        known = {item.casefold() for item in rules[part]}
        # Only a name kept whole can be matched later, so one with other characters isn't added.
        if value and value.casefold() not in known and packs.NAME.match(value):
            rules[part].append(value)
            draft.add(source.key, f"The file's {label} is now {quoted(value)}", "Same id.")
    return resource


def find_moved(source, resources: dict, draft: Draft) -> dict | None:
    """A file gone under every known name: look for an unknown one holding the same figures."""
    mapping = BY_SOURCE[source.key]
    last = Snapshot.objects.filter(source=source.key).first()
    if last is None or not mapping.unique:
        return None
    before = Table.of(last.columns, (values for _, values in last.cells()))
    used = {spec["resource_id"] for spec in draft.content["files"].values()}
    others = [
        r
        for r in resources.values()
        if r["id"] not in used
        and file_name(r).casefold().endswith((".csv", ".xlsx"))
        and "cpop" not in f"{r.get('name', '')} {file_name(r)}".casefold()
    ]
    matching = []
    for resource in others[:MOST_CANDIDATES]:
        try:
            content = fetch(resource["url"])
            place_ = find_table(content, source.format, header_names(source.key, last))
            _, columns, rows = parse(content, source.format, place_)
        except ValueError:
            continue
        if repeats(mapping, draft.content, before, Table.of(columns, rows)):
            matching.append(resource)
    if len(matching) != 1 or not re.match(r"^[0-9a-f-]{36}$", str(matching[0]["id"])):
        return None
    draft.content["files"][source.key]["resource_id"] = matching[0]["id"]
    draft.add(source.key, "The file was replaced by a new one", "It holds the same figures.")
    return locate(source, resources, draft)


def repeats(mapping: Mapping, pack: dict, before: Table, now: Table) -> bool:
    old, new = place(mapping, pack, before.columns), place(mapping, pack, now.columns)
    needed = {column.target for column in mapping.columns if column.if_missing == FAIL}
    if not needed <= new.at.keys() or not needed <= old.at.keys():
        return False
    pairs = paired_rows(mapping, before, old.at, now, new.at)
    numbers = [c.target for c in mapping.columns if c.type == "number"]
    compared = [t for t in numbers or old.at if t in old.at and t in new.at]
    return all(proves(pairs, old.at[t], new.at[t]) for t in compared) and bool(compared)


# Columns


@dataclass
class Placed:
    at: dict[str, int] = field(default_factory=dict)  # silver column -> position
    unknown: list[int] = field(default_factory=list)
    clashes: list[str] = field(default_factory=list)


def place(mapping: Mapping, pack: dict, columns: list[str]) -> Placed:
    """Where each column is, by known names only: no guesses."""
    result, taken = Placed(), set()
    for column in mapping.columns:
        known = {normalise(name) for name in known_names(mapping, column, pack)}
        matches = [p for p, n in enumerate(columns) if p not in taken and normalise(n) in known]
        if len(matches) > 1:
            both = " and ".join(quoted(columns[p]) for p in matches)
            result.clashes.append(f"{both} could both be {column.target}")
        if matches:
            result.at[column.target] = matches[0]
            taken.update(matches)
    left_out = {normalise(n) for n in (*mapping.drop, *packs.dropped(pack, mapping.source))}
    result.unknown = [
        p for p, n in enumerate(columns) if p not in taken and normalise(n) not in left_out
    ]
    return result


def alike(before: str, now: str) -> bool:
    if before == now:
        return True
    try:
        return same(to_number(before), to_number(now))
    except ValueError:
        return False


def paired_rows(mapping, before: Table, old_at: dict, now: Table, new_at: dict) -> list[tuple]:
    """The rows for the same council, year and so on in both versions."""

    def by_key(table, at):
        return {tuple(row[at[name]] for name in mapping.unique): row for row in table.rows}

    old, new = by_key(before, old_at), by_key(now, new_at)
    return [(row, new[key]) for key, row in old.items() if any(key) and key in new]


def proves(pairs: list[tuple], old: int, new: int) -> bool:
    """Does the new column repeat the old one's values, on enough rows to be sure?"""
    filled = [(a[old], b[new]) for a, b in pairs if a[old]]
    both = [(a, b) for a, b in filled if b]
    matching = [a for a, b in both if alike(a, b)]
    return (
        len(both) >= max(MIN_ROWS, len(filled) / 2)
        and len(matching) >= len(both) * PROVED
        and len(set(matching)) >= MIN_DIFFERENT
    )


def same_values(before: Table, old: int, now: Table, new: int, count: bool) -> bool:
    """For columns that rows can't be paired on: are the values themselves the same?"""
    a = Counter(row[old] for row in before.rows if row[old])
    b = Counter(row[new] for row in now.rows if row[new])
    if not count:
        a, b = Counter(set(a)), Counter(set(b))
    shared = (a & b).total()
    return len(a) >= MIN_DIFFERENT and shared >= a.total() * PROVED and shared >= b.total() * 0.8


def compare(mapping: Mapping, draft: Draft, now: Table, before: Table | None) -> bool:
    """Add what changed since `before` to the draft. Return whether the draft reads it fully."""
    key, start = mapping.source, len(draft.findings)
    placed = place(mapping, draft.content, now.columns)
    old = place(mapping, draft.content, before.columns) if before else Placed()
    for clash in placed.clashes:
        draft.add(key, clash, proved=False)

    def renames(targets, test) -> None:
        """Take each missing column that exactly one unknown column proves to be, and vice versa."""
        found = {t: [p for p in placed.unknown if test(t, p)] for t in targets}
        for target, positions in found.items():
            rivals = [t for t, others in found.items() if t != target and positions[0:1] == others]
            if len(positions) != 1 or rivals:
                continue
            name = plain(now.columns[positions[0]], 200)
            if not normalise(name) or normalise(name) != normalise(now.columns[positions[0]]):
                continue  # a blank or odd name can't be written in a pack
            columns = draft.content["files"][key]["columns"]
            columns.setdefault(target, []).append(name)
            draft.add(
                key,
                f"{quoted(name)} is the new name of {quoted(before.columns[old.at[target]])}",
                "Its values are the same in the rows both versions have.",
            )
            placed.at[target] = positions[0]
            question(target, name)
            placed.unknown.remove(positions[0])

    needed = {c.target for c in mapping.columns if c.if_missing == FAIL}
    expected = [t for t in (old.at if before else needed) if t not in placed.at]
    offered = [plain(now.columns[p], 200) for p in placed.unknown]

    def question(target, chosen="") -> None:
        was = f", which was {quoted(before.columns[old.at[target]])}" if before else ""
        draft.ask(key, "column", target, f"Which column is {target}{was}?", offered, (), chosen)

    for target in expected:
        name = draft.choices.get((key, "column", target))
        position = next((p for p in placed.unknown if plain(now.columns[p], 200) == name), None)
        if position is not None and normalise(name) == normalise(now.columns[position]):
            draft.content["files"][key]["columns"].setdefault(target, []).append(name)
            draft.add(key, f"{quoted(name)} is {target}", CHOSEN)
            placed.at[target] = position
            placed.unknown.remove(position)
            question(target, name)
    if before:
        missing = [t for t in old.at if t not in placed.at]
        keys = [t for t in missing if t in mapping.unique]
        # Rows are paired by the key columns, so those are settled first, by their values.
        renames(keys, lambda t, p: same_values(before, old.at[t], now, p, count=False))
        rest = [t for t in missing if t not in mapping.unique]
        if not mapping.unique:
            renames(rest, lambda t, p: same_values(before, old.at[t], now, p, count=True))
        elif rest and all(t in placed.at and t in old.at for t in mapping.unique):
            pairs = paired_rows(mapping, before, old.at, now, placed.at)
            renames(rest, lambda t, p: proves(pairs, old.at[t], p))
    lost = [t for t in (old.at if before else needed) if t not in placed.at]
    unknown = [now.columns[p] for p in placed.unknown]
    if lost:
        shown = ", ".join(quoted(name) for name in unknown[:20]) or "none"
        for target in lost:
            question(target)
            was = f" (was {quoted(before.columns[old.at[target]])})" if before else ""
            draft.add(
                key, f"No column found for {target}{was}", f"Unknown columns: {shown}.", False
            )
    else:
        for position, name in zip(placed.unknown, unknown, strict=True):
            if not name.strip() and not any(row[position] for row in now.rows):
                continue  # an empty column, as Excel often leaves at the edge
            safe = plain(name, 200)
            if not normalise(safe) or normalise(safe) != normalise(name):
                draft.add(key, f"A new column has an unusable name: {quoted(name)}", "", False)
                continue
            draft.content["files"][key]["drop"].append(safe)
            draft.add(
                key,
                f"A new column, {quoted(name)}, isn't used",
                "This pack leaves it out. Ask Claude if you'd like it in the app.",
            )
    compare_values(mapping, draft, now, placed.at, before, old.at)
    return all(finding.proved for finding in draft.findings[start:])


def compare_values(mapping, draft: Draft, now: Table, at: dict, before, old_at: dict) -> None:
    """Names inside the file that the rules read: councils and years."""
    if not mapping.unique:
        return  # lists such as the corrections: their names aren't used to join anything
    key = mapping.source
    if "year" in at:
        odd = sorted({r[at["year"]] for r in now.rows if r[at["year"]]} - {""})
        if odd := [year for year in odd if not good_year(year)]:
            shown = ", ".join(quoted(year) for year in odd[:5])
            draft.add(key, f"Years not written like 2024-25: {shown}", "", False)
    if "local_authority" not in at:
        return
    councils, position = draft.content["councils"], at["local_authority"]
    names = {row[position] for row in now.rows if row[position]}
    known = {name: packs.council_name(draft.content, name) for name in names}
    absent = sorted(councils.keys() - set(known.values()))
    for name in sorted(n for n, council in known.items() if council not in councils):
        safe = plain(name, 200)
        usable = bool(normalise(safe)) and normalise(safe) == normalise(name)
        label = f"Which council is {quoted(name)}?"
        chosen = draft.choices.get((key, "council", safe))
        if usable and chosen in councils:
            councils[chosen].append(safe)
            draft.add(key, f"{quoted(name)} is another spelling of {quoted(chosen)}", CHOSEN)
            draft.ask(key, "council", safe, label, absent, sorted(councils.keys()), chosen)
            absent = [council for council in absent if council != chosen]
            continue
        proved = [
            council
            for council in absent
            if before and same_council(mapping, draft, council, name, before, old_at, now, at)
        ]
        if usable:
            settled = proved[0] if len(proved) == 1 else ""
            draft.ask(key, "council", safe, label, absent, sorted(councils.keys()), settled)
        if len(proved) == 1 and usable:
            councils[proved[0]].append(safe)
            absent.remove(proved[0])
            draft.add(
                key,
                f"{quoted(name)} is another spelling of {quoted(proved[0])}",
                "Its figures are the same in the years both versions have.",
            )
        else:
            draft.add(key, f"A council name nobody knows: {quoted(name)}", "", False)


def same_council(mapping, draft, council, name, before, old_at, now, at) -> bool:
    numbers = [
        c.target for c in mapping.columns if c.type == "number" and c.target in at.keys() & old_at
    ]
    others = [n for n in mapping.unique if n != "local_authority"]
    if not numbers or not all(n in at and n in old_at for n in others):
        return False
    old = {
        tuple(row[old_at[n]] for n in others): row
        for row in before.rows
        if packs.council_name(draft.content, row[old_at["local_authority"]]) == council
    }
    pairs = [
        (old[row_key], row)
        for row in now.rows
        if row[at["local_authority"]] == name
        and (row_key := tuple(row[at[n]] for n in others)) in old
    ]
    # Its own figures only: the Scotland and family group ones are the same for several councils.
    own = [n for n in numbers if not n.startswith(("scotland_", "family_"))]
    return bool(own) and proves(pairs, old_at[own[0]], at[own[0]])


# The whole draft


def draft_for(source_name: str, base: dict, choices: dict | None = None) -> Draft:
    """An empty draft: the newest pack, numbered as the next."""
    content = copy.deepcopy(base)
    for key in packs.SOURCES[source_name]:
        spec = content["files"].setdefault(
            key, {"resource_id": "", "titles": [], "file_names": [], "columns": {}, "drop": []}
        )
        spec.setdefault("drop", [])
    content["number"] = base["number"] + 1
    return Draft(content, choices=choices or {})


def compare_saved(draft: Draft, source_key: str) -> None:
    """Go through every saved version in order, each against the last one read fully."""
    mapping, good = BY_SOURCE[source_key], None
    for snapshot in Snapshot.objects.filter(source=source_key).order_by("pk"):
        now = Table.of(snapshot.columns, (values for _, values in snapshot.cells()))
        if compare(mapping, draft, now, good):
            good = now


def explain(draft: Draft, made: str) -> None:
    """Date the draft and say what changed."""
    changes = [finding.what for finding in draft.findings if finding.proved]
    waiting = sum(not finding.proved for finding in draft.findings)
    why = "; ".join(dict.fromkeys(changes)) or "The files changed in a way that needs a person"
    if waiting:
        why = f"{waiting} not settled yet. {why}"
    # Quotes and other marks are fine here: it's text, shown escaped, of at most 1,000 characters.
    draft.content["made"], draft.content["why"] = made, f"{why}."[:1000]


def finish(draft: Draft, base: dict, made: str) -> Draft:
    """Date and explain the draft, then test it on every saved version."""
    explain(draft, made)
    try:
        packs.validate(draft.content)
    except packs.PackError as error:
        draft.problems.append(f"The draft isn't a valid pack: {plain(str(error), 200)}")
        number, why = draft.content["number"], draft.content["why"]
        draft.content = copy.deepcopy(base) | {"number": number, "made": made, "why": why}
        return draft
    problem, _ = packs.try_pack(draft.content)
    if problem:
        draft.problems.append(plain(problem, 300))
    for key in packs.SOURCES[draft.content["source"]]:
        draft.problems += [f"{BY_SOURCE[key].title}: {p}" for p in check_latest(key, draft)]
    return draft


def check_latest(key: str, draft: Draft) -> list[str]:
    """The checks an install would run on the newest version, against the one before it."""
    mapping = BY_SOURCE[key]
    versions = list(Snapshot.objects.filter(source=key).order_by("-pk")[:2])
    if len(versions) < 2 or not mapping.unique:
        return []
    tables = []
    for snapshot in versions:
        resolution = resolve(mapping, snapshot, None, draft.content)
        try:
            if resolution.error:
                raise MappingError(resolution.error)
            tables.append((read_rows(mapping, resolution, snapshot)[0], resolution))
        except MappingError:
            return []  # try_pack has already said so
    (now, resolution), (before, _) = tables
    return [plain(p, 300) for p in check(mapping, now, resolution, before).problems]
