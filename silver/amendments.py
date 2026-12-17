"""Work out what changed in a row after it was first published.

Amendments come only from our own evidence: each saved version of a file is compared
with the one before. A figure that appears where there was none isn't an amendment,
and neither is a difference in rounding.

The publisher also keeps a list of corrections. It isn't taken on trust: each claim is
checked against our versions and kept apart from the amendments, with the outcome.
"""

import math
from collections import defaultdict
from datetime import datetime
from decimal import Decimal

CONFIRMED = "confirmed"  # our own versions show the same change
NOT_CHECKED = "not checked"  # it fits our figures, but was made before our first version
DISAGREES = "disagrees"  # we have never held the figure it says is now correct


def decimals(number: float) -> int:
    return max(0, -Decimal(repr(number)).normalize().as_tuple().exponent)


def same(before, now) -> bool:
    """Whether two figures are equal, or differ only in how far they were rounded.

    The publisher moves between two decimals and full precision, so figures are
    compared at the coarser of the two. 0.4 is read as 0.40, so 0.4 to 0.42 counts.
    """
    if before == now:
        return True
    if not isinstance(before, float) or not isinstance(now, float):
        return False
    if math.isclose(before, now, rel_tol=1e-6):
        return True
    places = max(2, min(decimals(before), decimals(now)))
    return abs(before - now) <= 0.5 * 10**-places * (1 + 1e-6)


def differences(before: dict, now: dict) -> dict:
    """{column: {"from", "to"}} for each figure that replaced an earlier one."""
    return {
        name: {"from": old, "to": now[name]}
        for name, old in before.items()
        if old not in (None, "") and not same(old, now[name])
    }


class History:
    """The latest tracked figures and amendments for each row, built version by version."""

    def __init__(self, track: tuple[str, ...]):
        self.track = track
        self.figures: dict[tuple, dict] = {}
        self.amendments: dict[tuple, list] = defaultdict(list)

    def start_from(self, items: dict) -> None:
        for key, item in items.items():
            self.figures[key] = {name: getattr(item, name) for name in self.track}
            if item.amendments:
                self.amendments[key] = list(item.amendments)

    def add_version(self, items: dict, found: datetime) -> int:
        """Compare one version with those before it. Return how many rows were amended."""
        amended = 0
        for key, item in items.items():
            now = {name: getattr(item, name) for name in self.track}
            if changes := differences(self.figures.get(key, {}), now):
                self.amendments[key].append({"found": found.isoformat(), "changes": changes})
                amended += 1
            self.figures[key] = now
        return amended


def check_corrections(
    current: float | None, amendments: list | None, corrections: list, basis: str
) -> list | None:
    """Check each published correction for one row against what we know.

    `corrections` holds (found, before, after) with figures by column name. The list
    doesn't say if it means cash or real terms, so a mismatch only counts against cash.
    """
    ours = [a["changes"]["value"] for a in amendments or [] if "value" in a["changes"]]
    held = [current, *(change["from"] for change in ours)]
    checked = []
    for found, before, after in corrections:
        changes = differences(before, after)
        if not changes or any(changes == earlier["changes"] for earlier in checked):
            continue  # nothing replaced, or the same claim in a later copy of the list
        if any(
            same(change["from"], before["value"]) and same(change["to"], after["value"])
            for change in ours
        ):
            outcome = CONFIRMED
        elif any(same(value, after["value"]) for value in held):
            outcome = NOT_CHECKED
        elif basis == "cash":
            outcome = DISAGREES
        else:
            continue
        checked.append({"found": found.isoformat(), "changes": changes, "outcome": outcome})
    return checked or None
