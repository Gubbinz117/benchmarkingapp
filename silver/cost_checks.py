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
FEW = 3  # councils that can differ in one cost and year without it being our mistake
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

    published = IndicatorValue.objects.filter(
        owner=None, price_basis="cash", code__in=costs, numerator__isnull=False
    ).order_by("code", "year", "local_authority")
    figures = published.values_list("code", "year", "local_authority", "numerator")
    return differ(costs, spent, loaded, figures)


def differ(costs: dict, spent: dict, loaded: set[str], published) -> tuple[dict, list[dict]]:
    """Rebuild each published cost: (council counts by cost and year, every difference).

    `spent` is figures by council for each (workbook, service, line), and `published` gives
    (indicator, year, council, figure).
    """
    compared: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    differences = []
    for code, year, council, figure in published:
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


def published_costs() -> list[tuple]:
    """The LGBF's costs from its newest saved cash file. For the collector, which keeps the
    files but builds no clean data."""
    from bronze.models import Snapshot

    from .automap import resolve
    from .mappings import BY_SOURCE
    from .read import MappingError, read_rows

    mapping = BY_SOURCE["lgbf_cash"]
    snapshot = Snapshot.objects.filter(source="lgbf_cash").first()
    if snapshot is None:
        return []
    try:
        items, _, _ = read_rows(mapping, resolve(mapping, snapshot, None), snapshot)
    except MappingError:
        logger.exception("Couldn't read the LGBF's costs")
        return []
    return [
        (row.code, row.year, row.local_authority, row.numerator)
        for row in items.values()
        if row.numerator is not None
    ]


class Trial:
    """Whether new rules still rebuild the LGBF's costs, before anyone else gets them."""

    def __init__(self, pack: dict):
        self.costs, self.spent, self.loaded = pack["costs"], defaultdict(dict), set()
        terms = [term for found in self.costs.values() for term in found]
        self.wanted = {(term["return"], term["service"], term["line"]) for term in terms}

    def add(self, source: str, reading) -> None:
        self.loaded.add(source)
        code = source.split("_", 2)[2]
        for (council, service, line), amount in reading.amounts.items():
            if (code, service, line) in self.wanted:
                self.spent[source, service, line][council] = float(amount.value)

    def compare(self) -> tuple[dict, dict[tuple, int]]:
        published = [row for row in published_costs() if row[0] in self.costs]
        compared, differences = differ(self.costs, self.spent, self.loaded, published)
        wrong: dict[tuple, int] = defaultdict(int)
        for item in differences:
            wrong[item["code"], item["year"]] += 1
        return compared, wrong

    def problems(self, before: Trial) -> list[str]:
        """Costs that most likely are read wrongly now, though not with the rules `before`.

        A few councils always differ, and some years' forms never asked for a cost's parts.
        """
        (compared, wrong), (compared_before, wrong_before) = self.compare(), before.compare()
        found = [
            f"{code} in {year} doesn't match the LGBF for {count} of "
            f"{compared[code][year]} councils"
            for (code, year), count in sorted(wrong.items())
            if count > max(FEW, wrong_before.get((code, year), 0))
        ]
        lost = {(c, y) for c, years in compared_before.items() if c in self.costs for y in years}
        return found + [
            f"{code} in {year} can't be rebuilt any more"
            for code, year in sorted(lost)
            if year not in compared.get(code, {})
        ]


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
