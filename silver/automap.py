"""Work out which source column fills each silver column.

In order of priority:
1. what someone chose on the mapping page
2. names in the rule pack (packs.py), then in mappings.py, ignoring case, spaces and punctuation
3. a best guess, from a similar name or from values matching the previous version

Guesses are flagged so that someone checks them. A guessed number column is held back by
checks.py unless it repeats the previous figures.
"""

from dataclasses import dataclass, field
from difflib import SequenceMatcher

from bronze.models import Snapshot

from . import packs
from .mappings import FAIL, WARN, Mapping
from .models import Build, MappingChoice

CHOSEN, MATCHED, GUESSED = "chosen", "matched", "guessed"
MISSING, UNAVAILABLE = "missing", "unavailable"

SIMILAR_NAME = 0.8
SIMILAR_VALUES = 0.7
CLEAR_LEAD = 0.05
SAMPLE_ROWS = 3000


@dataclass
class Resolution:
    positions: dict[str, int] = field(default_factory=dict)  # silver column -> source position
    how: dict[str, str] = field(default_factory=dict)  # silver column -> one of the words above
    extras: dict[str, int] = field(default_factory=dict)  # extra column -> source position
    new: list[int] = field(default_factory=list)  # source positions nobody has decided about
    error: str = ""
    pack: dict | None = None  # the rule pack used

    def targets(self, *how: str) -> list[str]:
        return [target for target, value in self.how.items() if value in how]


def normalise(name: str) -> str:
    return "".join(character for character in name.casefold() if character.isalnum())


def column_keys(names: list[str]) -> list[str]:
    """A stable key per source column. Blank and repeated names also get their position."""
    keys = []
    for position, name in enumerate(names):
        key = normalise(name)
        keys.append(f"{key}#{position}" if not key or key in keys else key)
    return keys


def to_number(value: str) -> float | None:
    """Raise ValueError for anything that isn't a finite number."""
    if not value:
        return None
    result = float(value.replace(",", ""))
    if result != result or result in (float("inf"), float("-inf")):
        raise ValueError(value)
    return result


def all_numbers(values: set[str]) -> bool:
    try:
        for value in values:
            to_number(value)
    except ValueError:
        return False
    return True


def sample(snapshot: Snapshot) -> list[set[str]]:
    """The distinct values in the first rows of each source column."""
    columns = [set() for _ in snapshot.columns]
    for values in snapshot.rows.values_list("values", flat=True)[:SAMPLE_ROWS]:
        for seen, value in zip(columns, values, strict=False):
            if value := value.strip():
                seen.add(value)
    return columns


def guess(mapping: Mapping, snapshot: Snapshot, targets: set[str], free: list[int]):
    """Return {target: position} for matches that are strong and have no close rival."""
    keys, values = column_keys(snapshot.columns), sample(snapshot)
    previous = (
        Build.objects.filter(source=mapping.source, ok=True, snapshot_id__lt=snapshot.pk)
        .select_related("snapshot")
        .first()
    )
    old_keys = column_keys(previous.snapshot.columns) if previous else []
    old_values = sample(previous.snapshot) if previous else []

    scores, pack = {}, packs.current(mapping.source)
    for column in mapping.columns:
        if column.target not in targets:
            continue
        names = {normalise(n) for n in (column.target, *known_names(mapping, column, pack))}
        before = set()
        if previous and (used := previous.columns.get(column.target)) and used["key"] in old_keys:
            names.add(used["key"])
            before = old_values[old_keys.index(used["key"])]
        for position in free:
            now = values[position]
            if column.type == "number" and not (now and all_numbers(now)):
                continue
            score = max(SequenceMatcher(None, keys[position], name).ratio() for name in names)
            score = score if score >= SIMILAR_NAME else 0
            if min(len(before), len(now)) >= 3:
                shared = len(before & now) / max(len(before), len(now))
                if shared >= SIMILAR_VALUES:
                    score = max(score, shared)
                elif column.type == "text" and shared < 0.1:
                    score = 0  # a similar name, but plainly different contents
            if score:
                scores[column.target, position] = score

    found = {}
    for (target, position), score in sorted(scores.items(), key=lambda item: -item[1]):
        if target in found or position in found.values():
            continue
        rivals = [
            other
            for (t, p), other in scores.items()
            if (t == target) != (p == position) and t not in found and p not in found.values()
        ]
        if all(score - other >= CLEAR_LEAD for other in rivals):
            found[target] = position
    return found


CURRENT = object()  # the pack in use


def known_names(mapping: Mapping, column, pack: dict | None) -> tuple[str, ...]:
    return (*packs.column_names(pack, mapping.source, column.target), *column.names)


def resolve(
    mapping: Mapping, snapshot: Snapshot, choice: MappingChoice | None, pack=CURRENT
) -> Resolution:
    if pack is CURRENT:
        pack = packs.current(mapping.source)
    result = Resolution(pack=pack)
    names, keys = snapshot.columns, column_keys(snapshot.columns)
    position_of = {key: position for position, key in enumerate(keys)}
    chosen = choice.targets if choice else {}

    for column in mapping.columns:
        key = chosen.get(column.target)
        if key == "":
            result.how[column.target] = UNAVAILABLE
        elif key in position_of:  # a chosen column that has since gone falls back to automatic
            result.positions[column.target] = position_of[key]
            result.how[column.target] = CHOSEN
    for key, name in (choice.extras if choice else {}).items():
        if key in position_of:
            result.extras[name] = position_of[key]

    taken = {*result.positions.values(), *result.extras.values()}
    for column in mapping.columns:
        if column.target in result.how:
            continue
        known = {normalise(name) for name in known_names(mapping, column, pack)}
        matches = [p for p, name in enumerate(names) if p not in taken and normalise(name) in known]
        if len(matches) > 1:
            both = " and ".join(f'"{names[position]}"' for position in matches)
            result.error = f"{both} could both be {column.target}. Choose one."
        if matches:
            result.positions[column.target] = matches[0]
            result.how[column.target] = MATCHED
            taken.update(matches)

    drop = (*mapping.drop, *packs.dropped(pack, mapping.source))
    left_out = {normalise(name) for name in drop} | set(choice.ignored if choice else [])
    free = [p for p, key in enumerate(keys) if p not in taken and key not in left_out]
    unfilled = {column.target for column in mapping.columns if column.target not in result.how}
    if free and unfilled:
        for target, position in guess(mapping, snapshot, unfilled, free).items():
            result.positions[target] = position
            result.how[target] = GUESSED
            free.remove(position)
    result.new = free

    for column in mapping.columns:
        if column.target not in result.how:
            result.how[column.target] = (
                MISSING if column.if_missing in (FAIL, WARN) else UNAVAILABLE
            )
    absent = [
        c.target
        for c in mapping.columns
        if c.if_missing == FAIL and c.target not in result.positions
    ]
    if absent and not result.error:
        unknown = ", ".join(names[position] for position in free) or "none"
        result.error = (
            f"No source column found for: {', '.join(absent)}. Unrecognised columns: {unknown}"
        )
    return result
