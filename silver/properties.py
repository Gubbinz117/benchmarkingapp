"""The properties of an indicator, where each starts from, and how to edit it.

Starting values come from Spatial Hub's indicator information and metadata, are worked
out from the figures, or come from starting/lgbf_repo.csv, which was copied from
https://github.com/SC-TPP/LGBF (MIT licence, see LICENSE-LGBF.txt). An edit made in the
app replaces the starting value; everything else keeps following the source.
"""

import csv
import math
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from statistics import median

from .formats import is_valid
from .models import Indicator, IndicatorInfo, IndicatorMetadata, IndicatorValue

TEXT, SUGGEST, LONG, NUMBER, AIM, FORMAT = "text", "suggest", "long", "number", "aim", "format"
INFO, METADATA, WORKED_OUT, REPO = "info", "metadata", "worked out", "repo"


@dataclass(frozen=True)
class Property:
    name: str
    label: str
    kind: str = TEXT
    origin: str = REPO
    source: str = ""  # silver field, if the name differs
    help: str = ""


SECTIONS = {
    "Ranking and grouping": (
        Property("aim", "Aim", AIM, WORKED_OUT, help="Decides who ranks first."),
        Property(
            "target",
            "Target value",
            NUMBER,
            WORKED_OUT,
            help="Only for “Closer to a target”. Write 100% as 1.",
        ),
        Property("service_area", "Service area", SUGGEST, INFO),
        Property("category", "Category", SUGGEST, INFO),
        Property(
            "measure_type",
            "Measure type",
            SUGGEST,
            INFO,
            help="For “Percentage”, changes are shown in percentage points.",
        ),
        Property("unit", "Unit", SUGGEST, INFO),
        Property("family_grouping", "Family grouping", SUGGEST, INFO),
    ),
    "Reporting": (
        Property("committee", "Committee", SUGGEST),
        Property("council_service", "Council service", SUGGEST),
        Property("report_group", "Report group", SUGGEST),
        Property("report_subgroup", "Report subgroup", SUGGEST),
    ),
    "Numerator and denominator": (
        Property("numerator_title", "Numerator", TEXT, INFO),
        Property(
            "numerator_multiplier",
            "Numerator multiplier",
            NUMBER,
            WORKED_OUT,
            help="Turns the published figure into whole units, e.g. 1000 for £000.",
        ),
        Property("denominator_title", "Denominator", TEXT, INFO),
        Property(
            "denominator_multiplier",
            "Denominator multiplier",
            NUMBER,
            WORKED_OUT,
            help="E.g. 0.001 for a rate per 1,000 people, or 52 for a weekly cost.",
        ),
    ),
    "Display": (
        Property("number_format", "Number format", FORMAT, INFO, help="E.g. 0.0%, £#,### or 0.0"),
        Property("change_format", "Change format", FORMAT, INFO, help='E.g. 0.0% or 0.0 "pp"'),
        Property("numerator_format", "Numerator format", FORMAT, INFO),
        Property("denominator_format", "Denominator format", FORMAT, INFO),
        Property("axis_min", "Chart axis minimum", NUMBER),
        Property("axis_max", "Chart axis maximum", NUMBER),
        Property(
            "dashed_years",
            "Years to show as a dashed line",
            help="Separate with semicolons, e.g. 2019-20;2020-21",
        ),
    ),
    "Titles, notes and source": (
        Property("title", "Title", TEXT, INFO),
        Property("sort_code", "Sortable code", TEXT, WORKED_OUT),
        Property("description", "Description", LONG, METADATA),
        Property("data_source", "Data source", LONG, METADATA),
        Property("reporting_period", "Reporting period", SUGGEST, INFO),
        Property("reporting_basis", "Year type", SUGGEST, METADATA, "reporting_period"),
        Property("publication_frequency", "Publication frequency", SUGGEST, INFO),
        Property("base_year", "First year", TEXT, METADATA),
        Property("most_recent_year", "Most recent year", TEXT, METADATA),
        Property("source_updated", "Last updated at source", TEXT, METADATA, "last_updated"),
        Property("continuity", "Continuity of the data", LONG, METADATA),
        Property("series_break", "Series break", TEXT, INFO),
        Property("series_break_text", "Series break note", LONG, INFO),
        Property("notes", "Additional notes", LONG, METADATA),
        Property("numerator_link", "Numerator link", TEXT, METADATA),
        Property("denominator_link", "Denominator link", TEXT, METADATA),
        Property("family_group_type", "Family group type", SUGGEST, METADATA),
    ),
}
PROPERTIES = tuple(item for section in SECTIONS.values() for item in section)
# Changing any of these changes ranks, changes or averages.
USED_IN_CALCULATIONS = {
    "aim",
    "target",
    "measure_type",
    "numerator_multiplier",
    "denominator_multiplier",
}

# Plausible denominator multipliers: plain, per 1,000, per 10,000, percentage, weekly, £000.
KNOWN_SCALES = (1, 0.001, 0.0001, 0.01, 52, 1000)


def tidy(value: str) -> str:
    """Browsers send line breaks as CRLF, so compare text with those evened out."""
    return value.replace("\r\n", "\n").replace("\r", "\n").strip()


def default_aim(ranking: str, metadata_ranking: str, percentage: bool) -> tuple[str, float | None]:
    words = ranking.casefold().strip()
    if words == "ascending":
        return "lower", None
    if words == "descending":
        return "higher", None
    if words.startswith("absolute"):
        wording = f"{words} {metadata_ranking.casefold()}".replace("zero", "0")
        if found := re.search(r"close(?: to)? (\d+(?:\.\d+)?)(%?)", wording):
            number = float(found[1])
            return "target", number / 100 if found[2] and percentage else number
        return "target", None
    return "", None


def default_multipliers(code: str, numerator_title: str) -> tuple[float | None, float | None]:
    """Find the scaling that makes numerator / denominator equal the published value."""
    rows = (
        IndicatorValue.objects.filter(code=code, price_basis="cash")
        .exclude(numerator=None)
        .exclude(denominator=None)
        .exclude(numerator=0)
        .exclude(value=None)
        .exclude(value=0)
        .values_list("value", "numerator", "denominator")
    )
    factors = [value * denominator / numerator for value, numerator, denominator in rows]
    if not factors or not (factor := median(factors)):
        return None, None
    numerator_scale = 1000.0 if "£000" in numerator_title else 1.0
    wanted = numerator_scale / factor
    for scale in KNOWN_SCALES:
        if math.isclose(wanted, scale, rel_tol=0.02):
            return numerator_scale, float(scale)
    return 1.0, 1.0  # not a simple division, so leave the figures as published


@cache
def repo_values() -> dict[str, dict[str, str]]:
    path = Path(__file__).parent / "starting" / "lgbf_repo.csv"
    with path.open(encoding="utf-8", newline="") as file:
        return {row["code"]: row for row in csv.DictReader(file)}


def defaults(code: str) -> dict:
    """Starting values for every property of one indicator."""
    sources = {
        INFO: IndicatorInfo.objects.filter(code=code).first(),
        METADATA: IndicatorMetadata.objects.filter(code=code).first(),
    }
    values = {}
    for item in PROPERTIES:
        if item.origin in sources:
            values[item.name] = tidy(
                getattr(sources[item.origin], item.source or item.name, "") or ""
            )
        else:
            text = repo_values().get(code, {}).get(item.name, "")
            values[item.name] = read_property(item, text) if text or item.kind == NUMBER else ""
    info, metadata = sources[INFO], sources[METADATA]
    values["title"] = values["title"] or (metadata.title if metadata else "") or code
    values["aim"], values["target"] = default_aim(
        info.ranking_type if info else "",
        metadata.ranking_type if metadata else "",
        values["measure_type"].casefold() == "percentage",
    )
    values["numerator_multiplier"], values["denominator_multiplier"] = default_multipliers(
        code, values["numerator_title"]
    )
    values["sort_code"] = re.sub(r"^(\D+?)\s*(\d)", r"\1 \2", code)
    return values


def read_property(item: Property, text: str):
    """Turn submitted text into a value. Raise ValueError with a message if it's wrong."""
    text = tidy(text)
    if item.kind == NUMBER:
        if not text:
            return None
        try:
            number = float(text.replace(",", ""))
        except ValueError:
            number = math.nan
        if not math.isfinite(number):
            raise ValueError("enter a number.")
        if item.name.endswith("_multiplier") and number <= 0:
            raise ValueError("enter a number above 0.")
        return number
    if item.kind == AIM:
        # Pasted from a spreadsheet, it's the words shown in the table.
        words = {label.casefold(): key for key, label in Indicator.AIMS.items()}
        text = words.get(text.casefold(), text)
        if text not in Indicator.AIMS:
            raise ValueError("choose an aim.")
    if item.kind == FORMAT and text and not is_valid(text):
        raise ValueError("include a 0 or # where the number goes.")
    if item.name in ("title", "sort_code") and not text:
        raise ValueError("this can't be empty.")
    return text
