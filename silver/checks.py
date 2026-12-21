"""Checks a new version passes before it replaces the clean data (plan A, docs/datasets/lgbf.md).

A problem holds the new version back: the last good figures stay, administrators are told,
and one of them can look and accept it, because a council or indicator may really change.
A warning is only shown.

New versions are compared with the rows they would replace. On a first install there is
nothing to compare with, so the expected councils below stand in.
"""

import re
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from . import packs
from .amendments import same
from .automap import GUESSED, Resolution
from .mappings import Mapping
from .models import IndicatorInfo, IndicatorValue

# The 32 councils, as the LGBF spells them, if there's no rule pack. Other spellings are held.
COUNCILS = frozenset(
    {
        "Aberdeen City", "Aberdeenshire", "Angus", "Argyll & Bute", "Clackmannanshire",
        "Dumfries & Galloway", "Dundee City", "East Ayrshire", "East Dunbartonshire",
        "East Lothian", "East Renfrewshire", "Edinburgh City", "Eilean Siar", "Falkirk", "Fife",
        "Glasgow City", "Highland", "Inverclyde", "Midlothian", "Moray", "North Ayrshire",
        "North Lanarkshire", "Orkney Islands", "Perth & Kinross", "Renfrewshire",
        "Scottish Borders", "Shetland Islands", "South Ayrshire", "South Lanarkshire",
        "Stirling", "West Dunbartonshire", "West Lothian",
    }
)  # fmt: skip

KEEP_ROWS = 0.95  # fewer rows than this share of last time is held back
PROVED = 0.95  # share of overlapping figures a guessed column must repeat
MIN_OVERLAP = 10
RATIO_HELD, RATIO_NOW = 0.9, 0.5  # value = numerator / denominator × scale
MOVED, SAME_FACTOR = 0.8, 0.8  # most past figures moved, by one factor
UNIT_FACTOR = (0.5, 2.0)  # outside this, a common factor is a change of unit
BLANKED = 0.5  # a year losing more than half its figures
MANY_AMENDED = 0.2
YEAR = re.compile(r"^(\d{4})-(\d{2})$")
SHOWN = 5


@dataclass
class Findings:
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def listed(values, limit: int = SHOWN) -> str:
    values = sorted(str(value) for value in values)
    more = f" and {len(values) - limit} more" if len(values) > limit else ""
    return ", ".join(values[:limit]) + more


def current_rows(mapping: Mapping) -> list:
    return list(mapping.model.objects.filter(**mapping.constants))


def check(mapping: Mapping, items: dict, resolution: Resolution, old: dict | None = None):
    """Compare a new version's rows (`items`, by key) with the rows they would replace.

    Those are the clean data's current rows, unless `old` gives others (watch.py does).
    """
    found = Findings()
    if not mapping.unique:
        return found  # lists such as the corrections can grow and shrink freely
    if old is None:
        old = {
            tuple(getattr(row, name) for name in mapping.unique): row
            for row in current_rows(mapping)
        }
    new = items
    if old and len(new) < len(old) * KEEP_ROWS:
        found.problems.append(
            f"It has {len(new):,} rows, {len(old) - len(new):,} fewer than the current "
            f"{len(old):,}. Files are sometimes cut short."
        )
    for name in ("local_authority", "year", "code"):
        if name not in mapping.unique:
            continue
        before = {getattr(row, name) for row in old.values()}
        now = {getattr(row, name) for row in new.values()}
        label = {"local_authority": "councils", "year": "years", "code": "indicators"}[name]
        if lost := before - now:
            found.problems.append(f"These {label} are no longer in it: {listed(lost)}.")
        if name == "year" and (odd := {y for y in now if not good_year(y)}):
            found.problems.append(f"Years not written like 2024-25: {listed(odd)}.")
        if name == "local_authority":
            expected = expected_councils(resolution.pack)
            known = before | expected
            if known and (unknown := now - known):
                found.problems.append(
                    f"Council names not seen before: {listed(unknown)}. A council may have been "
                    "renamed, which would split its figures."
                )
            if not old and (absent := expected - now):
                found.problems.append(f"These councils are missing: {listed(absent)}.")
        if name == "code" and not old and mapping.model is IndicatorValue:
            # Only a warning: the number of indicators really does go up and down between
            # releases. A cut-short file is caught by its broken last row or lost councils.
            least = expected_indicators(resolution.pack)
            if len(now) < least:
                found.warnings.append(
                    f"It has only {len(now)} indicators. Check the file is complete."
                )
    prove_guesses(mapping, resolution, old, new, found)
    if mapping.model is IndicatorValue:
        check_figures(old, new, found)
        check_codes(mapping, new, found)
    return found


def expected_councils(pack: dict | None) -> frozenset[str]:
    return packs.councils(pack) or COUNCILS


def expected_indicators(pack: dict | None) -> int:
    return (pack or {}).get("expected", {}).get("indicators", 0)


def good_year(year: str) -> bool:
    match = YEAR.match(year or "")
    return bool(match) and (int(match[1]) + 1) % 100 == int(match[2])


def prove_guesses(mapping, resolution, old, new, found) -> None:
    """A guessed number column is used only if it repeats the old figures (rule-packs.md)."""
    numbers = {column.target for column in mapping.columns if column.type == "number"}
    for target in resolution.targets(GUESSED):
        if target not in numbers:
            continue  # guesses for text may stay, flagged for someone to check
        pairs = [
            (getattr(old[key], target), getattr(row, target))
            for key, row in new.items()
            if key in old
            and getattr(old[key], target) is not None
            and getattr(row, target) is not None
        ]
        matching = sum(same(before, now) for before, now in pairs)
        if len(pairs) < MIN_OVERLAP or matching < len(pairs) * PROVED:
            found.problems.append(
                f"{target} comes from a column chosen by its name alone, and its figures don't "
                f"repeat the current ones ({matching:,} of {len(pairs):,} the same). Choose its "
                "column on the column mapping page, or accept it."
            )


def ratio(row) -> float | None:
    if row.value is None or not row.numerator or not row.denominator:
        return None
    base = row.numerator / row.denominator
    return row.value / base if base else None


def steady(ratios: list[float]) -> tuple[float | None, float]:
    """The usual ratio, and the share of rows within 1% of it."""
    if not ratios:
        return None, 0.0
    middle = statistics.median(ratios)
    if not middle:
        return None, 0.0
    return middle, sum(abs(r / middle - 1) < 0.01 for r in ratios) / len(ratios)


def check_figures(old: dict, new: dict, found: Findings) -> None:
    by_code_old, by_code_new = defaultdict(list), defaultdict(list)
    for key, row in old.items():
        by_code_old[row.code].append((key, row))
    for key, row in new.items():
        by_code_new[row.code].append((key, row))

    swapped, units = [], []
    changed = overlap = 0
    amended_codes = set()
    for code, rows in by_code_new.items():
        before_rows = by_code_old.get(code, [])
        # 1. Where value was numerator ÷ denominator × a scale, it still should be.
        usual, held = steady([r for _, row in before_rows if (r := ratio(row)) is not None])
        if usual and held >= RATIO_HELD:
            ratios = [r for _, row in rows if (r := ratio(row)) is not None]
            if len(ratios) >= MIN_OVERLAP:
                now = sum(abs(r / usual - 1) < 0.01 for r in ratios) / len(ratios)
                if now < RATIO_NOW:
                    swapped.append(code)
        # 2. Past figures that all moved by one factor: a change of unit.
        factors, moved = [], 0
        for key, row in rows:
            before = old.get(key)
            if before is None or before.value in (None, 0) or row.value is None:
                continue
            overlap += 1
            if not same(before.value, row.value):
                moved += 1
                changed += 1
                amended_codes.add(code)
                factors.append(row.value / before.value)
        compared = sum(
            1
            for key, row in rows
            if key in old and old[key].value not in (None, 0) and row.value is not None
        )
        if compared >= MIN_OVERLAP and moved >= compared * MOVED:
            factor, share = steady(factors)
            if (
                factor
                and share >= SAME_FACTOR
                and not UNIT_FACTOR[0] < abs(factor) < UNIT_FACTOR[1]
            ):
                units.append(f"{code} (× {factor:.3g})")
    if swapped:
        found.problems.append(
            "Figures no longer equal numerator ÷ denominator as they did, so columns may have "
            f"been swapped: {listed(swapped)}."
        )
    if units:
        found.problems.append(
            "Most past figures changed by the same factor, as if the unit changed: "
            f"{listed(units)}."
        )
    # 3. A year losing most of its figures.
    filled_old, filled_new = Counter(), Counter()
    for row in old.values():
        if row.value is not None:
            filled_old[row.year] += 1
    for row in new.values():
        if row.value is not None:
            filled_new[row.year] += 1
    blanked = [
        year
        for year, count in filled_old.items()
        if count >= 50 and filled_new[year] < count * BLANKED
    ]
    if blanked:
        found.problems.append(f"Most figures are now blank for {listed(blanked)}.")
    if overlap and changed > overlap * MANY_AMENDED:
        found.warnings.append(
            f"{changed:,} past figures changed, in {len(amended_codes)} indicators. Real-terms "
            "figures all change when prices are rebased."
        )


def check_codes(mapping: Mapping, new: dict, found: Findings) -> None:
    codes = {row.code for row in new.values()}
    described = set(IndicatorInfo.objects.values_list("code", flat=True))
    if described and (unknown := codes - described):
        found.warnings.append(f"Not in the indicator information yet: {listed(unknown)}.")
    other = "cash" if mapping.constants.get("price_basis") == "real" else "real"
    them = IndicatorValue.objects.filter(owner=None, price_basis=other)
    for name, label in (("code", "indicators"), ("local_authority", "councils"), ("year", "years")):
        theirs = set(them.values_list(name, flat=True).distinct())
        ours = {getattr(row, name) for row in new.values()}
        if theirs and theirs != ours:
            differ = listed(theirs ^ ours)
            found.warnings.append(f"The {other} file differs in {label}: {differ}.")
