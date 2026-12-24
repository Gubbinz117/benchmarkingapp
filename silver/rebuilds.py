"""Rebuild LGBF indicators from the sources behind them, as a check of our reading.

Each rebuild gives a figure for each council and LGBF year from the source tables. They're
compared with what the LGBF published, and every difference is recorded, never used: the
LGBF's own figures are never overridden (user's rule). Differences go to `to-review.md`.
How each source's periods line up with LGBF years was proved in its study (`docs/datasets/`),
because some LGBF years are labelled as split years where the source's are calendar years.
"""

import itertools
import logging
import math
import re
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
    # For a ratio of two measures of `table`: (numerator, denominator, scale), so a difference
    # can be explained by the publisher's corrections to either (`explain`).
    parts: tuple = ()
    # Versions of the source's figure, newest first: [(field, what, {(council, year): figure})].
    # A difference is explained if one gives the LGBF's figure (`older_match`).
    older: Callable[[], list] | None = None
    # For figures rebuilt from rounded counts: {(council, LGBF year): (lowest, highest)} the true
    # counts allow. The LGBF's figure differs only if it's outside that range.
    spread: Callable[[], dict] | None = None
    # What the Detail tab shows first: (measure, the measure it's a share of), from `table`.
    shows: tuple = ()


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


def charter_check(indicator: str, numerator: str, denominator: str) -> Rebuild:
    return Rebuild(
        indicator, "value", None, charter(numerator, denominator), "shr.charter",
        (numerator, denominator, 1),
    )  # fmt: skip


# SEPA (docs/datasets/05-sepa-waste.md). ENV06 is recycled over generated, for a calendar year: the
# LGBF labels 2025 as 2025-26. Each council-year from SEPA's own tables where it has them; else
# from the 2021 tables' revisions to 2020, as first published (what the LGBF had); else the rate as
# the next year's tables give it (2024, whose own tables weren't published).


COMMUNITY = (
    "At home with parents", "With friends or relatives",
    "With foster carers provided by the council", "With foster carers bought by the council",
    "In other community settings",
)  # fmt: skip


def in_the_community() -> dict[tuple[str, str], float]:
    """CHN09: the share of looked after children placed in the community, of all placements."""
    every = by_year("csw.placements", "children", placement="All placements")
    parts = [by_year("csw.placements", "children", placement=p) for p in COMMUNITY]
    return {
        key: sum(part[key] for part in parts) / total
        for key, total in every.items()
        if total and all(key in part for part in parts)
    }


def cared_for_at_home() -> tuple[dict, dict]:
    """SW03a: people 65 and over getting personal care at home, of them and long-stay care home
    residents; and the range the true counts allow, as both are published rounded to 10 (the
    LGBF uses the unrounded ones, so from 2021-22 it differs a little)."""
    home = by_year("fpnc.personal_care_at_home", "value", age="65 and over")
    homes = by_year("fpnc.care_home_residents", "value", age="65 and over")
    share, spread = {}, {}
    for key, value in home.items():
        if key in homes and value + homes[key]:
            share[key] = value / (value + homes[key])
            low, high = max(value - 5, 0), value + 5
            spread[key] = (low / (low + homes[key] + 5), high / (high + max(homes[key] - 5, 0)))
    return share, spread


def as_fraction(table: str, measure: str, **dims) -> Callable[[], dict]:
    """A table's percentages as the LGBF's fractions, by (council, LGBF year)."""
    return lambda: {key: value / 100 for key, value in by_year(table, measure, **dims).items()}


def rounded(figures: dict, half: float) -> dict:
    """The range each published figure covers, rounded to the nearest 2 × `half`."""
    return {key: (value - half, value + half) for key, value in figures.items()}


def curriculum_gap(organiser: str) -> Callable[[], dict]:
    """CHN14: the least deprived fifth's percentage achieving the expected level, less the most
    deprived fifth's, in percentage points, P1, P4 and P7 combined."""

    def fifth(quintile: str) -> dict:
        return by_year("sch.curriculum_levels_deprivation", "share", organiser=organiser,
                       stage="P1, P4 and P7 combined", deprivation=quintile)  # fmt: skip

    def make() -> dict:
        least = fifth("SIMD Quintile 5 - least deprived")
        most = fifth("SIMD Quintile 1 - most deprived")
        return {key: value - most[key] for key, value in least.items() if key in most}

    return make


# Scottish Welfare Fund and Discretionary Housing Payments (docs/datasets/16-welfare-fund-dhp.md).


def decided_in_year(table: str, *within: str) -> Callable[[], dict]:
    """The share of grants decided in time over a year's four quarters added up, each quarter
    from its own release: the LGBF's own way (CORP09, CORP10). Years without all four, none."""

    def make() -> dict:
        found: dict[tuple[str, str], dict[str, float]] = defaultdict(lambda: defaultdict(float))
        quarters: dict[tuple[str, str], set] = defaultdict(set)
        rows = SourceValue.objects.filter(
            table__key=table, area_type="council", value__isnull=False,
            measure__in=[*within, "decided"],
        ).exclude(lgbf_year="")  # fmt: skip
        for area, year, period, measure, value in rows.values_list(
            "area", "lgbf_year", "period", "measure", "value"
        ):
            found[area, year][measure] += value
            quarters[area, year].add(period)
        return {
            key: sum(parts[m] for m in within) / parts["decided"]
            for key, parts in found.items()
            if len(quarters[key]) == 4 and parts["decided"]
        }

    return make


def survey_average(table: str, satisfied: str, no_opinion: str = "") -> Callable[[], dict]:
    """The household survey's satisfaction as the LGBF gives it: each survey year's share
    satisfied, of those with an opinion, as a whole percent; then the average of the three
    latest survey years (2024-25 is 2022, 2023 and 2024: none was asked by council in 2020 and
    2021). Pooled years (2007/2008) aren't used."""

    def make() -> dict:
        shares, none_ = figures(table, satisfied), figures(table, no_opinion) if no_opinion else {}
        found: dict[str, dict[int, int]] = {}
        for (council, when), share in shares.items():
            if re.fullmatch(r"\d{4}", when):
                asked = 1 - none_.get((council, when), 0)
                found.setdefault(council, {})[int(when)] = math.floor(100 * share / asked + 0.5)
        made = {}
        for council, years in found.items():
            for year in years:
                window = [y for y in sorted(years) if y <= year][-3:]
                if len(window) == 3:
                    made[council, f"{year}-{(year + 1) % 100:02d}"] = (
                        sum(years[y] for y in window) / 300
                    )
        return made

    return make


def emission_kind(kind: str, source: str) -> str:
    """What a line of a council's climate report is, for CLIM03 to CLIM05, by its words (councils
    name lines themselves): "gas", "electricity", "road" (petrol, diesel, cars, vans and lorries),
    "bus" (local buses) or ""."""
    kind, source = kind.lower(), source.lower()
    if "natural gas" in source:
        return "gas"
    if kind.startswith("electricity") or "electricity" in source:
        return "electricity"
    if re.search(r"rail|taxi|flight|ferry|air\b|tram|underground|coach", source):
        return ""
    if kind.startswith(
        ("transport - car", "transport - van", "transport - hgv", "transport - motorbike")
    ):
        return "road"
    if re.search(r"\b(petrol|diesel)\b", source) and "gas oil" not in source:
        return "road"
    if re.search(r"local bus|bus \(local", source):
        return "bus"
    if re.search(r"\bcar\b|\bvan\b|hgv", source):
        return "road"
    return ""


def report_tonnes(kind: str) -> Callable[[], dict]:
    """A kind of line's tonnes of CO2e added up, each council's report, by LGBF year. Road
    transport counts local buses from 2023-24: the LGBF's figures fit that, and not before
    (22 to 24 councils a year to 2022-23 without them, 25 and 29 since with them)."""

    def make() -> dict:
        found: dict[tuple[str, str], float] = defaultdict(float)
        rows = SourceValue.objects.filter(
            table__key="ccr.emissions", measure="tonnes", area_type="council", value__isnull=False
        ).exclude(lgbf_year="")
        for area, year, value, dims in rows.values_list("area", "lgbf_year", "value", "dims"):
            what = emission_kind(dims.get("type", ""), dims.get("source", ""))
            if what == kind or kind == "road" and what == "bus" and year >= "2023-24":
                found[area, year] += value
        return dict(found)

    return make


def year_ratio(table: str, numerator: str, denominator: str) -> dict:
    top, bottom = by_year(table, numerator), by_year(table, denominator)
    return {key: value / bottom[key] for key, value in top.items() if bottom.get(key)}


def releases(table: str, numerator: str, denominator: str, count: int = 8) -> Callable[[], list]:
    """A ratio as each of the newest saved releases of a family gave it, newest first, for a
    table that reads only the newest (`family: newest`): the LGBF takes the release out when it
    was made, and later releases revise it (CORP11's 2025-26, revised in June)."""

    def make() -> list:
        import gzip

        from bronze.models import Snapshot

        from . import datasets, packs, tidy

        source, name = table.split(".", 1)
        pack = packs.active_pack(source)
        spec = pack.content["tables"].get(name) if pack else None
        if not spec or spec.get("family", {}).get("read") != "newest":
            return []
        keys = sorted(set(Snapshot.objects.filter(
            source__regex=rf"^{re.escape(spec['files'][0])}_[0-9]{{6}}$"
        ).values_list("source", flat=True)), reverse=True)[:count]  # fmt: skip
        found = []
        for key in keys:
            snapshot = Snapshot.objects.filter(source=key).first()
            try:
                reading = tidy.read(gzip.decompress(snapshot.original.content), snapshot.encoding,
                                    spec, pack.content["councils"], key,
                                    datasets.engine_of(pack.content))  # fmt: skip
            except tidy.ReadError as error:  # an older release in another layout
                logger.info("Rebuilds: %s left out, it can't be read: %s", key, error)
                continue
            parts: dict[str, dict] = {numerator: {}, denominator: {}}
            for value in reading.values:
                if value.area_type == "council" and value.measure in parts and value.year:
                    parts[value.measure][value.area, value.year] = value.value
            top, bottom = parts[numerator], parts[denominator]
            figures_ = {k: v / bottom[k] for k, v in top.items() if v is not None and bottom.get(k)}
            found.append(("the release", f"to {key[-2:]}/{key[-6:-2]}", figures_))
        return found

    return make


def by_year(table: str, measure: str, **dims) -> dict[tuple[str, str], float]:
    """A table's councils' figures for one measure and breakdown, by (council, LGBF year)."""
    rows = SourceValue.objects.filter(
        table__key=table, measure=measure, area_type="council", value__isnull=False
    ).exclude(lgbf_year="")
    return {
        (area, year): value
        for area, year, value, row_dims in rows.values_list("area", "lgbf_year", "value", "dims")
        if row_dims == dims
    }


def march(table: str, measure: str, **dims) -> Callable[[], dict]:
    """A monthly table's March figures by LGBF year: the LGBF takes the financial year's last
    month (2024-25 is March 2025), shown by the claimant counts matching every council."""

    def make() -> dict:
        rows = SourceValue.objects.filter(
            table__key=table, measure=measure, area_type="council", value__isnull=False,
            period__endswith="-03",
        ).exclude(lgbf_year="")  # fmt: skip
        fields = rows.values_list("area", "lgbf_year", "value", "dims")
        return {(area, year): value for area, year, value, found in fields if found == dims}

    return make


def low_pay() -> dict:
    """ECON07: the survey's percentage, which the LGBF writes as a fraction."""
    return {k: v / 100 for k, v in by_year("ashe.below_living_wage_percent", "percent").items()}


def per_person(table: str) -> Callable[[], dict]:
    return lambda: by_year(table, "per_person")


# ECON08's release and premises for each LGBF year, each proved on all 32 councils
# (docs/datasets/09). Later years: July of the year the financial year ends, all premises.
BROADBAND = {
    "2021-22": ("ofcom.coverage", "2022-09"),
    "2022-23": ("ofcom.coverage", "2023-09"),
    "2023-24": ("ofcom.coverage", "2025-07"),
    "2024-25": ("ofcom.coverage_homes", "2025-07"),
    "2025-26": ("ofcom.coverage", "2026-07"),
}


def broadband() -> dict:
    """ECON08: 1 minus the premises that can't get 30 Mbit/s over all premises, by counts."""
    found, tables = {}, {}
    for table in ("ofcom.coverage", "ofcom.coverage_homes"):
        unable = figures(table, "premises", service="Can't get 30 Mbit/s")
        every = figures(table, "all_premises")
        tables[table] = {k: 1 - v / every[k] for k, v in unable.items() if every.get(k)}
    periods = {period for _, period in tables["ofcom.coverage"]}
    rules = dict(BROADBAND)
    for period in periods:
        start = int(period[:4]) - 1
        rules.setdefault(f"{start}-{(start + 1) % 100:02d}", ("ofcom.coverage", period))
    for year, (table, period) in rules.items():
        for (council, found_in), value in tables[table].items():
            if found_in == period:
                found[council, year] = value
    return found


def recycling(table: str, **dims) -> dict:
    top, bottom = by_year(table, "recycled", **dims), by_year(table, "generated", **dims)
    return {key: value / bottom[key] for key, value in top.items() if bottom.get(key)}


def percent(table: str, **dims) -> dict:
    return {k: v / 100 for k, v in by_year(table, "recycled_percent", **dims).items()}


def env06_versions() -> list:
    """SEPA's figures for each council-year, newest first: as revised a year later, then as first
    published. Proved on 448 council-years: the LGBF mostly takes the newest."""
    return [
        ("the rate given in the next year's tables", percent("sepa.rate_a_year_later")),
        ("the revised figures", recycling("sepa.revisions", version="revised")),
        ("its own year's tables", recycling("sepa.household")),
        ("the rate as first published", percent("sepa.revisions", version="original")),
        ("the figures as first published", recycling("sepa.revisions", version="original")),
    ]


def env06() -> dict:
    found = {}
    for _, figures_ in reversed(env06_versions()):  # newest wins
        found.update(figures_)
    return found


def env06_older() -> list:
    return [("SEPA's recycling rate", what, figures_) for what, figures_ in env06_versions()]


def older_match(rebuild: Rebuild, council: str, year: str, theirs: float, versions) -> list:
    """The older version of the source's figure that gives the LGBF's, as an explanation."""
    allowed = rounding(theirs) if rebuild.tolerance is None else rebuild.tolerance
    newest = next((f[council, year] for _, _, f in versions if (council, year) in f), None)
    for field, what, figures_ in versions:
        value = figures_.get((council, year))
        if value is not None and abs(value - theirs) <= allowed and value != newest:
            return [{"field": f"{field}, {what}", "old": round(value, 6),
                     "new": round(newest, 6), "on": "", "version": True}]  # fmt: skip
    return []


# National Records of Scotland (docs/datasets/06-statistics-gov-scot.md). The LGBF divides by the
# mid-year estimate, mid-2025 for 2025-26, as NRS has revised it since.


def people(lowest: int, highest: int | None = None) -> Callable[[], dict]:
    """Each council's people aged `lowest` to `highest` (None: all ages), by LGBF year."""

    def make() -> dict:
        if lowest == 0 and highest is None:
            return by_year("nrs.population", "people", sex="Persons", age="All ages")
        found: dict[tuple[str, str], float] = defaultdict(float)
        ages = {str(a) for a in range(lowest, min(highest or 200, 89) + 1)}
        if highest is None or highest >= 90:
            ages.add("90 and over")
        rows = SourceValue.objects.filter(
            table__key="nrs.population", measure="people", area_type="council",
            value__isnull=False, dims__sex="Persons",
        ).exclude(lgbf_year="")  # fmt: skip
        for area, year, value, dims in rows.values_list("area", "lgbf_year", "value", "dims"):
            if dims.get("age") in ages:
                found[area, year] += value
        return dict(found)

    return make


def population_check(indicator: str, lowest: int = 0, highest: int | None = None) -> Rebuild:
    return Rebuild(indicator, "denominator", None, people(lowest, highest), "nrs.population")


# Explaining differences by the regulator's corrections. Its log is never taken as evidence on its
# own (CLAUDE.md): a difference is explained only if putting back the old values of the fields it
# corrected gives the LGBF's figure, to the LGBF's own rounding.

CORRECTIONS = "shr.corrections"
REFERENCE = re.compile(r"^\s*C?\d+(?:\.\d+)*(?:\s*\([a-z]\))?(?:\s*&\s*\d+)?\s*-?\s*", re.I)


def field_words(text: str) -> str:
    """A log's field without the form's reference number: "31.1 Gross rent arrears" → words."""
    from .tidy import plain

    return plain(REFERENCE.sub("", text.replace("*[auto-calc]*", "")))


def corrections() -> dict[tuple[str, str], list[dict]]:
    """{(council, period): [{field, words, old, new, on}]} from the regulator's logs."""
    rows = SourceValue.objects.filter(
        table__key=CORRECTIONS, area_type="council", measure__in=("old_value", "new_value")
    )
    lines: dict[tuple, dict] = {}
    for area, period, measure, value, dims in rows.values_list(
        "area", "period", "measure", "value", "dims"
    ):
        key = (area, period, dims.get("line"), dims.get("field", ""))
        item = lines.setdefault(key, {
            "field": dims.get("field", ""), "words": field_words(dims.get("field", "")),
            "on": dims.get("corrected_on") or dims.get("reported_on", ""), "old": None, "new": None,
        })  # fmt: skip
        item["old" if measure == "old_value" else "new"] = value
    found: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for (area, period, *_), item in lines.items():
        found[area, period].append(item)
    return found


def measure_words(table: str, measure: str) -> set[str]:
    from .packs import active_pack
    from .tidy import plain

    source, key = table.split(".", 1)
    pack = active_pack(source)
    spec = (pack.content["tables"].get(key, {}) if pack else {}).get("measures", {})
    return {plain(name) for name in spec.get(measure, {}).get("names", [])}


def explain(rebuild: Rebuild, council: str, year: str, theirs: float, logged, figures_) -> list:
    """The corrections whose old values give the LGBF's figure, or [] if none does."""
    numerator, denominator, scale = rebuild.parts
    current = [figures_[0].get((council, year)), figures_[1].get((council, year))]
    if None in current:
        return []
    words = [measure_words(rebuild.table, numerator), measure_words(rebuild.table, denominator)]
    found = [
        [item for item in logged.get((council, year), [])
         if item["words"] in words[n] and item["old"] is not None]
        for n in (0, 1)
    ]  # fmt: skip
    allowed = rounding(theirs) if rebuild.tolerance is None else rebuild.tolerance
    for top, bottom in itertools.product([None, *found[0]], [None, *found[1]]):
        if top is None and bottom is None:
            continue
        a = top["old"] if top else current[0]
        b = bottom["old"] if bottom else current[1]
        if b and abs(a / b * scale - theirs) <= allowed:
            return [
                {"field": item["field"], "old": item["old"], "new": item["new"], "on": item["on"]}
                for item in (top, bottom) if item
            ]  # fmt: skip
    return []


CHECKS = {
    "phs": (
        Rebuild(
            "CHN17",
            "value",
            0.00006,
            chn17,
            "phs.child_development",
            shows=("concern_any", "reviews"),
        ),  # fmt: skip
        Rebuild("SW08", "numerator", 0.5, sw08, "phs.delayed_discharge_bed_days"),
        Rebuild(
            "SW06",
            "value",
            None,
            lambda: by_year(
                "phs.integration_indicators",
                "rate",
                indicator="NI14 Readmissions within 28 days (per 1,000 discharges)",
            ),
            "phs.integration_indicators",
        ),
    ),  # fmt: skip
    "nrs": tuple(
        population_check(code)
        for code in (
            "C&L04",
            "CLIM03",
            "CLIM04",
            "CLIM05",
            "ECON05",
            "ECON06",
            "ENV03a",
            "ENV05",
            "ENV05a",
            "ENV05b",
        )
    )
    + (
        population_check("ECON12a", 16, 64),
        population_check("ECON12b", 16, 24),
        # Not SW08: its people aged 75 and over are no year of NRS's estimates as revised.
    ),
    "sepa": (Rebuild("ENV06", "value", None, env06, "sepa.household", older=env06_older),),
    "nomis": (
        Rebuild(
            "ECON12a",
            "numerator",
            None,
            march("nomis.claimants", "claimants", sex="All", age="16 and over"),
            "nomis.claimants",
        ),
        Rebuild(
            "ECON12b",
            "numerator",
            None,
            march("nomis.claimants", "claimants", sex="All", age="16 to 24"),
            "nomis.claimants",
        ),
    ),  # fmt: skip
    "ashe": (Rebuild("ECON07", "value", None, low_pay, "ashe.below_living_wage_percent"),),
    "ofcom": (Rebuild("ECON08", "value", None, broadband, "ofcom.coverage"),),
    "sch": (
        Rebuild(
            "CHN04",
            "value",
            None,
            as_fraction("sch.attainment_5_plus", "share", level="5+ at SCQF Level 5 or better"),
            "sch.attainment_5_plus",
        ),
        Rebuild(
            "CHN05",
            "value",
            None,
            as_fraction("sch.attainment_5_plus", "share", level="5+ at SCQF Level 6 or better"),
            "sch.attainment_5_plus",
        ),
        Rebuild(
            "CHN06",
            "value",
            None,
            as_fraction(
                "sch.attainment_5_plus_deprivation",
                "share",
                deprivation="0-20% (Most Deprived)",
                level="5+ at SCQF Level 5 or better",
            ),
            "sch.attainment_5_plus_deprivation",
        ),
        Rebuild(
            "CHN07",
            "value",
            None,
            as_fraction(
                "sch.attainment_5_plus_deprivation",
                "share",
                deprivation="0-20% (Most Deprived)",
                level="5+ at SCQF Level 6 or better",
            ),
            "sch.attainment_5_plus_deprivation",
        ),
        Rebuild(
            "CHN11",
            "value",
            None,
            as_fraction("sch.destinations", "share", level="Positive Destination"),
            "sch.destinations",
        ),
        Rebuild(
            "CHN13a",
            "value",
            None,
            as_fraction(
                "sch.curriculum_levels",
                "share",
                stage="P1, P4 and P7 combined",
                organiser="Literacy",
            ),
            "sch.curriculum_levels",
        ),
        Rebuild(
            "CHN13b",
            "value",
            None,
            as_fraction(
                "sch.curriculum_levels",
                "share",
                stage="P1, P4 and P7 combined",
                organiser="Numeracy",
            ),
            "sch.curriculum_levels",
        ),
        Rebuild(
            "CHN14a", "value", None, curriculum_gap("Literacy"), "sch.curriculum_levels_deprivation"
        ),
        Rebuild(
            "CHN14b", "value", None, curriculum_gap("Numeracy"), "sch.curriculum_levels_deprivation"
        ),
        Rebuild(
            "CHN19a",
            "value",
            None,
            as_fraction("sch.attendance_years", "value", attendance="Attendance"),
            "sch.attendance_years",
        ),
        Rebuild(
            "CHN20a",
            "value",
            None,
            lambda: by_year("sch.exclusions_rate_years", "value"),
            "sch.exclusions_rate_years",
            # Published to one decimal place: the LGBF's two are from the unrounded rate.
            spread=lambda: rounded(by_year("sch.exclusions_rate_years", "value"), 0.05),
        ),
        Rebuild(
            "CHN19b",
            "value",
            None,
            as_fraction("sch.looked_after_attendance", "share", sex="Total"),
            "sch.looked_after_attendance",
        ),
        Rebuild(
            "CHN20b",
            "value",
            None,
            lambda: by_year("sch.looked_after_exclusions", "rate"),
            "sch.looked_after_exclusions",
        ),
    ),  # fmt: skip
    "fpnc": (
        Rebuild(
            "SW03a",
            "value",
            None,
            lambda: cared_for_at_home()[0],
            "fpnc.personal_care_at_home",
            spread=lambda: cared_for_at_home()[1],
        ),
    ),
    "csw": (Rebuild("CHN09", "value", None, in_the_community, "csw.placements"),),
    "sds": (
        Rebuild(
            "CHN21",
            "value",
            None,
            lambda: {
                key: value / 100  # a percentage; the LGBF's is a fraction
                for key, value in by_year(
                    "sds.age", "share", group="16 to 19", status="Participating"
                ).items()
            },
            "sds.age",
        ),
    ),
    # From 2023-24 only: the LGBF used End Child Poverty's estimates before (docs/datasets/10).
    "dwp": (
        Rebuild(
            "CHN24",
            "value",
            None,
            lambda: by_year("dwp.after_housing_costs", "share"),
            "dwp.after_housing_costs",
        ),
    ),
    # DESNZ's per person figures, by its own population (docs/datasets/08).
    "desnz": (
        Rebuild(
            "CLIM01", "value", None, per_person("desnz.carbon_dioxide"), "desnz.carbon_dioxide"
        ),
        Rebuild(
            "CLIM02", "value", None, per_person("desnz.within_influence"), "desnz.within_influence"
        ),
    ),
    "shr": (
        charter_check("HSN01b", "gross_rent_arrears_year_end", "rent_due_in_year"),
        charter_check("HSN02", "rent_lost_through_empty_properties", "rent_due_in_year"),
        charter_check(
            "HSN03", "properties_meeting_shqs_year_end", "properties_within_scope_of_shqs_year_end"
        ),
        charter_check(
            "HSN04b",
            "working_days_to_complete_non_emergency_repairs",
            "non_emergency_repairs_completed",
        ),
    ),
    "ccr": (
        Rebuild("CLIM03", "numerator", None, report_tonnes("road"), "ccr.emissions"),
        Rebuild("CLIM04", "numerator", None, report_tonnes("electricity"), "ccr.emissions"),
        Rebuild("CLIM05", "numerator", None, report_tonnes("gas"), "ccr.emissions"),
    ),
    "shs": (
        Rebuild(
            "C&L05a",
            "value",
            None,
            survey_average("shs.culture_9_1", "libraries_satisfied", "libraries_no_opinion"),
            "shs.culture_9_1",
        ),
        Rebuild(
            "C&L05c",
            "value",
            None,
            survey_average("shs.culture_9_1", "museums_satisfied", "museums_no_opinion"),
            "shs.culture_9_1",
        ),
        Rebuild(
            "C&L05d",
            "value",
            None,
            survey_average("shs.leisure_1", "satisfied", "no_opinion"),
            "shs.leisure_1",
        ),
        Rebuild(
            "CHN10",
            "value",
            None,
            survey_average("shs.schools_table_1", "satisfied"),
            "shs.schools_table_1",
        ),
    ),  # fmt: skip
    "pas": (
        Rebuild(
            "ECON03",
            "value",
            None,
            lambda: by_year(
                "pas.planning_business_and_industry_local",
                "no_pa_overall_average_time_weeks",
            ),
            "pas.planning_business_and_industry_local",
        ),
    ),
    "ctx": (Rebuild("CORP07", "value", None, as_fraction("ctx.in_year", "share"), "ctx.in_year"),),
    "swf": (
        Rebuild(
            "CORP09",
            "value",
            None,
            decided_in_year("swf.crisis_times", "same_day", "next_day"),
            "swf.crisis_times",
        ),
        Rebuild(
            "CORP10",
            "value",
            None,
            decided_in_year("swf.community_care_times", "within_15"),
            "swf.community_care_times",
        ),
        Rebuild(
            "CORP11",
            "value",
            None,
            lambda: year_ratio("swf.budgets", "spent", "budget"),
            "swf.budgets",
            older=releases("swf.budgets", "spent", "budget"),
        ),
        Rebuild(
            "CORP12",
            "value",
            None,
            lambda: year_ratio("swf.housing_payments_funding", "spent", "funding"),
            "swf.housing_payments_funding",
        ),
    ),  # fmt: skip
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
    logged, parts = {}, ()
    versions = rebuild.older() if rebuild.older else []
    spread = rebuild.spread() if rebuild.spread else {}
    if rebuild.parts:
        logged = corrections()
        parts = (figures(rebuild.table, rebuild.parts[0]), figures(rebuild.table, rebuild.parts[1]))
    published = list(published)
    # A year whose figures are all whole numbers was published to whole numbers (CHN20a in
    # 2012-13), though 54.0 alone can't show it. Counts are whole anyway, so this changes nothing.
    by_year_: dict[str, list[float]] = defaultdict(list)
    for _, year, theirs in published:
        by_year_[year].append(theirs)
    whole = {
        y for y, found in by_year_.items() if len(found) >= 5 and all(v == int(v) for v in found)
    }
    for council, year, theirs in published:
        if (council, year) not in ours:
            continue
        compared[year] += 1
        allowed = rounding(theirs) if rebuild.tolerance is None else rebuild.tolerance
        if rebuild.tolerance is None and year in whole:
            allowed = 0.5 * 1.0001
        low, high = spread.get((council, year), (ours[council, year],) * 2)
        if theirs < low - allowed or theirs > high + allowed:
            differences.append({
                "indicator": rebuild.indicator, "field": rebuild.field, "year": year,
                "council": council,
                "source": round(ours[council, year], 6), "lgbf": theirs,
            })  # fmt: skip
            if rebuild.parts:
                differences[-1]["explained"] = explain(
                    rebuild, council, year, theirs, logged, parts
                )
            elif rebuild.older:
                differences[-1]["explained"] = older_match(rebuild, council, year, theirs, versions)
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
