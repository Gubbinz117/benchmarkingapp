"""Turn cash into real terms with the LGBF's own inflation factors.

The LGBF publishes its costs in cash and in real terms, but not the factors between them.
They're the same for every council and cost in a year, so real divided by cash gives each
one exactly. Using them means our real figures line up with the LGBF's. They all change
when the LGBF moves its base year, so they're worked out again for each new version.
"""

import logging
from collections import defaultdict
from statistics import median

from django.db import transaction
from django.db.models import F

from .models import Build, CouncilSpending, IndicatorValue, PriceFactor

logger = logging.getLogger(__name__)

COUNT = "Number"  # the unit of things that aren't money
SMALLEST = 500  # rounding hides the factor in smaller sums
CLOSE = 1e-4
AGREE = 0.9  # a few can differ when only one of the two files has been corrected


def work_out() -> dict[str, float]:
    """The factor for each year. A year whose costs don't agree on one is left out."""
    shared = IndicatorValue.objects.filter(owner=None).exclude(numerator=None).order_by()
    names = ("code", "year", "local_authority", "numerator")
    cash = {row[:3]: row[3] for row in shared.filter(price_basis="cash").values_list(*names)}
    ratios = defaultdict(list)
    for code, year, council, real in shared.filter(price_basis="real").values_list(*names):
        before = cash.get((code, year, council))
        if before and abs(before) >= SMALLEST:
            ratios[code, year].append(real / before)
    # Numerators that aren't money, such as pupils, are the same in both files every year.
    money = {code for (code, _), found in ratios.items() if any(abs(r - 1) > CLOSE for r in found)}
    years = defaultdict(list)
    for (code, year), found in ratios.items():
        if code in money:
            years[year] += found
    factors = {}
    for year, found in years.items():
        factor = median(found)
        close = sum(abs(ratio - factor) <= CLOSE * abs(factor) for ratio in found)
        if factor > 0 and close >= AGREE * len(found):
            factors[year] = factor
        else:
            logger.error("Prices: the LGBF's costs for %s don't share one factor", year)
    return factors


def factors() -> dict[str, float]:
    return dict(PriceFactor.objects.values_list("year", "factor"))


def base_year() -> str:
    """The year whose money real terms are in."""
    return next((y for y, f in sorted(factors().items(), reverse=True) if abs(f - 1) < 1e-6), "")


def lgbf_key() -> str:
    """Changes with each new version of the LGBF's cash or real figures."""
    builds = Build.objects.filter(ok=True)
    found = (builds.filter(source=name).first() for name in ("lgbf_real", "lgbf_cash"))
    return " ".join(str(build.pk) if build else "-" for build in found)


def set_real(row: CouncilSpending, factor: float | None) -> None:
    if row.unit == COUNT:
        factor = 1
    for name in ("amount", "comparable_amount"):
        setattr(row, f"real_{name}", None if factor is None else getattr(row, name) * factor)


@transaction.atomic
def refresh() -> bool:
    """Work out the factors again if the LGBF changed, and reprice loaded spending."""
    key = lgbf_key()
    before = {item.year: item for item in PriceFactor.objects.all()}
    if before and all(item.key == key for item in before.values()):
        return False
    now = work_out()
    if not now and not before:
        return False
    for year in now.keys() | before.keys():
        factor = now.get(year)
        if factor is None or year not in before or before[year].factor != factor:
            money = CouncilSpending.objects.filter(year=year).exclude(unit=COUNT)
            money.update(
                real_amount=None if factor is None else F("amount") * factor,
                real_comparable_amount=None if factor is None else F("comparable_amount") * factor,
            )
    PriceFactor.objects.all().delete()
    PriceFactor.objects.bulk_create(
        PriceFactor(year=year, factor=factor, key=key) for year, factor in now.items()
    )
    logger.info("Prices: factors for %s years, in %s prices", len(now), base_year())
    return True
