"""Rebuild the LGBF's costs from council spending, and say where the two differ.

A test of our own reading, more than of the LGBF: its figures are never changed. When a rule or
a form goes wrong, a whole cost stops matching. A few single figures always differ, because
councils correct their returns at different times, so each difference is remembered and
administrators are only told about new ones.
"""

import logging
from collections import defaultdict
from datetime import datetime

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from .accounts_notice import tell
from .models import Build, CostCheck, CouncilSpending, IndicatorValue

logger = logging.getLogger(__name__)

# Raise this when a change to the comparison should redo it.
VERSION = 1
CLOSE = 1  # £000. Matches are exact but for rounding: none were 0.01 to 50 apart in 2026
MANY = 0.5  # more councils than this differing means the reading is probably wrong


def key_now(rules: str) -> str:
    """Changes with the rules, the LGBF's cash figures and any loaded workbook."""
    builds = Build.objects.filter(ok=True).order_by()
    lgbf = builds.filter(source="lgbf_cash").aggregate(last=Max("pk"))["last"]
    spending = builds.filter(source__startswith="lfr_").aggregate(last=Max("pk"))["last"]
    return f"{VERSION} {rules[:16]} {lgbf} {spending}"


def compare(costs: dict[str, list[dict]]) -> tuple[dict, list[dict]]:
    """How many councils were compared for each cost and year, and every difference."""
    terms = [term for found in costs.values() for term in found]
    spent: dict[tuple, dict[str, float]] = defaultdict(dict)
    rows = CouncilSpending.objects.filter(
        service_code__in={term["service"] for term in terms},
        measure_code__in={term["line"] for term in terms},
    ).order_by()
    names = ("workbook", "service_code", "measure_code", "local_authority", "amount")
    for workbook, service, line, council, amount in rows.values_list(*names):
        spent[workbook, service, line][council] = amount
    loaded = set(CouncilSpending.objects.order_by().values_list("workbook", flat=True).distinct())

    compared: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    differences = []
    published = IndicatorValue.objects.filter(
        owner=None, price_basis="cash", code__in=costs, numerator__isnull=False
    ).order_by("code", "year", "local_authority")
    for code, year, council, figure in published.values_list(
        "code", "year", "local_authority", "numerator"
    ):
        if any(f"lfr_{year}_{term['return']}" not in loaded for term in costs[code]):
            continue
        parts = [
            (term["sign"], spent[name])
            for term in costs[code]
            if (name := (f"lfr_{year}_{term['return']}", term["service"], term["line"])) in spent
        ]
        if not parts:  # that year's form didn't ask
            continue
        compared[code][year] += 1
        rebuilt = sum(sign * found.get(council, 0) for sign, found in parts)
        if abs(rebuilt - figure) > CLOSE:
            differences.append(
                {
                    "code": code,
                    "year": year,
                    "council": council,
                    "rebuilt": round(rebuilt, 3),
                    "published": round(figure, 3),
                }
            )
    return {code: dict(years) for code, years in compared.items()}, differences


def identity(item: dict) -> tuple:
    return tuple(item[name] for name in ("code", "year", "council", "rebuilt", "published"))


@transaction.atomic
def run(costs: dict[str, list[dict]], rules: str) -> CostCheck | None:
    """Compare again if anything changed. Returns the check if it was made."""
    key, last = key_now(rules), CostCheck.objects.first()
    if last and last.key == key:
        return None
    now = timezone.now()
    compared, differences = compare(costs)
    if not compared and not last:  # nothing loaded yet
        return None
    known = {identity(item): item["since"] for item in last.differences} if last else {}
    for item in differences:
        item["since"] = known.get(identity(item), now.isoformat())
    new = [item for item in differences if identity(item) not in known]
    # What could be rebuilt before and can't now stays listed until it can be again.
    before = {(c, y) for c, years in last.compared.items() for y in years} if last else set()
    were_lost = {tuple(item) for item in last.lost} if last else set()
    lost = sorted(
        (code, year)
        for code, year in before | were_lost
        if code in costs and year not in compared.get(code, {})
    )
    check, _ = CostCheck.objects.update_or_create(
        pk=1,
        defaults={
            "key": key,
            "checked_at": now,
            "compared": compared,
            "differences": differences,
            "lost": lost,
        },
    )
    warn(check, new, set(lost) - were_lost, first=last is None)
    logger.info("Costs: %s compared, %s differ from the LGBF's", check.total, len(differences))
    return check


def warn(check: CostCheck, new: list[dict], lost: set[tuple], first: bool) -> None:
    """Tell administrators once. A first check only warns of whole costs that don't match."""
    said, changed = [], {(item["code"], item["year"]) for item in new}
    if new and not first:
        codes = ", ".join(sorted({item["code"] for item in new}))
        said.append(f"{len(new)} new difference{'' if len(new) == 1 else 's'} ({codes}).")
    wrong = {
        group["code"]
        for group in groups(check)
        if group["many"] and (group["code"], group["year"]) in changed
    }
    if wrong:
        codes = ", ".join(sorted(wrong))
        said.append(f"Most councils differ for {codes}, so a file may have been read wrongly.")
    if lost:
        codes = ", ".join(sorted({code for code, _ in lost}))
        said.append(f"Some years can't be rebuilt any more ({codes}).")
    if said:
        tell("Costs don't match the LGBF", " ".join(said))


def groups(check: CostCheck) -> list[dict]:
    """The differences by cost and year, for the Data page."""
    found = defaultdict(list)
    for item in check.differences:
        found[item["code"], item["year"]].append(item)
    return [
        {
            "code": code,
            "year": year,
            "rows": [{**item, "since": datetime.fromisoformat(item["since"])} for item in items],
            "compared": check.compared[code][year],
            "many": len(items) > MANY * check.compared[code][year],
        }
        for (code, year), items in sorted(found.items())
    ]
