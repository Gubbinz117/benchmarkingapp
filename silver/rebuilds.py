"""Rebuild LGBF indicators from the sources behind them, as a check of our reading.

Each rebuild gives a figure for each council and LGBF year from the source tables. They're
compared with what the LGBF published, and every difference is recorded, never used: the
LGBF's own figures are never overridden (user's rule). Differences go to `to-review.md`.
How each source's periods line up with LGBF years was proved in its study (`docs/datasets/`),
because some LGBF years are labelled as split years where the source's are calendar years.
"""

import logging
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass

from django.utils import timezone

from .models import IndicatorValue, SourceCheck, SourceValue

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Rebuild:
    indicator: str
    field: str  # "value" or "numerator": what the LGBF publishes that we can rebuild
    tolerance: float | None  # the largest difference that's only rounding; None: the LGBF's own
    make: Callable[[], dict[tuple[str, str], float]]  # {(council, LGBF year): figure}
    table: str = ""  # the source table it reads, for the data map


def figures(table: str, measure: str, **dims) -> dict[tuple[str, str], float]:
    """A table's councils' figures for one measure and breakdown, by (council, period)."""
    rows = SourceValue.objects.filter(
        table__key=table, measure=measure, area_type="council", value__isnull=False
    )
    found = {}
    for area, period, value, row_dims in rows.values_list("area", "period", "value", "dims"):
        if all(row_dims.get(k) == v for k, v in dims.items()) and len(row_dims) >= len(dims):
            found[area, period] = value
    return found


def by_lgbf_year(table: str, measure: str, **dims) -> dict[tuple[str, str], float]:
    """The same, added up over each LGBF year by the table's own rule (months into years)."""
    rows = SourceValue.objects.filter(
        table__key=table, measure=measure, area_type="council", value__isnull=False
    ).exclude(lgbf_year="")
    found: dict[tuple[str, str], float] = defaultdict(float)
    months: dict[tuple[str, str], int] = defaultdict(int)
    for area, year, value, row_dims in rows.values_list("area", "lgbf_year", "value", "dims"):
        if row_dims == dims:
            found[area, year] += value
            months[area, year] += 1
    return {key: value for key, value in found.items() if months[key] == 12}


# Public Health Scotland (docs/datasets/01-phs.md).


def chn17() -> dict:
    """Share of children with no concern at their 27-30 month review, all areas or not."""
    reviews = figures("phs.child_development", "reviews")
    none = figures("phs.child_development", "no_concerns")
    partly = figures("phs.child_development", "no_concerns_not_all_valid")
    return {
        key: (none[key] + partly.get(key, 0)) / count
        for key, count in reviews.items()
        if count and key in none
    }


def sw08() -> dict:
    """Bed days people aged 75 and over spent delayed, for all reasons, April to March."""
    return by_lgbf_year(
        "phs.delayed_discharge_bed_days", "bed_days", age_group="75 and over", reason="all"
    )


# Scottish Housing Regulator (docs/datasets/04-housing-regulator.md). The LGBF's figure is the
# council's own numerator over its denominator; differences are usually the regulator's later
# corrections, which the LGBF hasn't taken in.


def ratio(table: str, numerator: str, denominator: str, scale: float = 1) -> dict:
    top, bottom = figures(table, numerator), figures(table, denominator)
    return {key: value / bottom[key] * scale for key, value in top.items() if bottom.get(key)}


def charter(numerator: str, denominator: str) -> Callable[[], dict]:
    return lambda: ratio("shr.charter", numerator, denominator)


CHECKS = {
    "phs": (
        Rebuild("CHN17", "value", 0.00006, chn17, "phs.child_development"),
        Rebuild("SW08", "numerator", 0.5, sw08, "phs.delayed_discharge_bed_days"),
    ),
    "shr": (
        Rebuild(
            "HSN01b",
            "value",
            None,
            charter("gross_rent_arrears_year_end", "rent_due_in_year"),
            "shr.charter",
        ),
        Rebuild(
            "HSN02",
            "value",
            None,
            charter("rent_lost_through_empty_properties", "rent_due_in_year"),
            "shr.charter",
        ),
        Rebuild(
            "HSN03",
            "value",
            None,
            charter("properties_meeting_shqs_year_end", "properties_within_scope_of_shqs_year_end"),
            "shr.charter",
        ),
        Rebuild(
            "HSN04b",
            "value",
            None,
            charter(
                "working_days_to_complete_non_emergency_repairs", "non_emergency_repairs_completed"
            ),
            "shr.charter",
        ),
    ),
}


def rounding(figure: float) -> float:
    """Half the last decimal place the LGBF published a figure to: 0.0878 allows 0.00005."""
    text = repr(float(figure))
    places = len(text.split(".")[-1]) if "." in text and "e" not in text else 9
    return 0.5 * 10**-places * 1.0001  # a hair over, for binary fractions


def compare(rebuild: Rebuild) -> tuple[dict[str, int], list[dict]]:
    ours = rebuild.make()
    published = IndicatorValue.objects.filter(
        owner=None,
        price_basis="cash",
        code=rebuild.indicator,
        **{f"{rebuild.field}__isnull": False},
    ).values_list("local_authority", "year", rebuild.field)
    compared: dict[str, int] = defaultdict(int)
    differences = []
    for council, year, theirs in published:
        if (council, year) not in ours:
            continue
        compared[year] += 1
        allowed = rounding(theirs) if rebuild.tolerance is None else rebuild.tolerance
        if abs(ours[council, year] - theirs) > allowed:
            differences.append({
                "indicator": rebuild.indicator, "field": rebuild.field, "year": year,
                "council": council,
                "source": round(ours[council, year], 6), "lgbf": theirs,
            })  # fmt: skip
    return dict(compared), differences


def run(source: str) -> SourceCheck | None:
    """Rebuild every indicator a source is behind, and record what differs. Never raises."""
    if source not in CHECKS:
        return None
    compared, differences = {}, []
    for rebuild in CHECKS[source]:
        try:
            compared[rebuild.indicator], found = compare(rebuild)
        except Exception:
            logger.exception("Rebuilding %s from %s failed", rebuild.indicator, source)
            continue
        differences += found
    check, _ = SourceCheck.objects.update_or_create(
        source=source,
        defaults={"checked_at": timezone.now(), "compared": compared, "differences": differences},
    )
    logger.info("Rebuilt from %s: %s differences", source, len(differences))
    return check
