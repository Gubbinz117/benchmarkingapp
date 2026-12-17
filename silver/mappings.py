"""The uniform silver columns, and the source names already known for each.

Day-to-day changes are made on the app's mapping page, which takes priority over
this file. Edit this file to make something permanent for everyone:

- Renamed at source: add the new name to that column's names and keep the old
  ones. Case, spaces and punctuation are ignored when matching.
- A new column that deserves its own typed field: add it to the model, make a
  migration, and add a `text` or `number` line here.
- Never wanted: add the name to `drop`.

Columns marked `if_missing=FAIL` identify a row. Without them the new version is
refused and the previous silver data stays in place.
"""

import hashlib
from dataclasses import dataclass, field

from django.db.models import Model

from . import models

FAIL, WARN, IGNORE = "fail", "warn", "ignore"

# Raise this when build.py changes in a way that should rebuild every table.
BUILD_VERSION = 2


@dataclass(frozen=True)
class Column:
    target: str
    names: tuple[str, ...]
    type: str
    if_missing: str = WARN


def text(target, *names, if_missing=WARN):
    return Column(target, names, "text", if_missing)


def number(target, *names, if_missing=WARN):
    return Column(target, names, "number", if_missing)


@dataclass(frozen=True)
class Mapping:
    source: str
    title: str
    model: type[Model]
    columns: tuple[Column, ...]
    drop: tuple[str, ...] = ()
    unique: tuple[str, ...] = ()  # one row is kept per combination of these
    track: tuple[str, ...] = ()  # columns whose later changes are recorded as amendments
    constants: dict[str, str | None] = field(default_factory=dict)

    @property
    def hash(self) -> str:
        return hashlib.sha256(f"{BUILD_VERSION} {self!r}".encode()).hexdigest()


def indicator_values(source: str, title: str, basis: str, numerator: str, drop=()) -> Mapping:
    """The real and cash files have the same layout with a different suffix."""
    return Mapping(
        source=source,
        title=title,
        model=models.IndicatorValue,
        constants={"price_basis": basis.lower(), "owner": None},
        unique=("code", "local_authority", "year"),
        # Not the Scotland and family figures: those move whenever any council's does.
        track=("value", "numerator", "denominator", "family_group"),
        columns=(
            text("code", "Code", "Indicators_Information_Code", if_missing=FAIL),
            text(
                "local_authority",
                "LocalAuthority",
                "LA_Information_LocalAuthority",
                if_missing=FAIL,
            ),
            text("year", "Year", "LGBF Year", "LA_Data_LGBF_Year", if_missing=FAIL),
            text("family_group", "FamilyGroup", "LA_Data_FamilyGroup", "FG_Data_FamilyGroup"),
            number(
                "value", f"LA_Indicator{basis}", f"LA_Data_LA_Indicator{basis}", if_missing=FAIL
            ),
            number("numerator", numerator, f"LA_Data_{numerator}"),
            number("denominator", f"LA_Den_{basis}", f"LA_Data_LA_Den_{basis}"),
            number(
                "scotland_value",
                f"Scotland_Indicator_{basis}",
                f"Scotland_Data_Scotland_Indicator_{basis}",
            ),
            number(
                "scotland_numerator",
                f"Scotland_Num_{basis}",
                f"Scotland_Data_Scotland_Num_{basis}",
            ),
            number(
                "scotland_denominator",
                f"Scotland_Den_{basis}",
                f"Scotland_Data_Scotland_Den_{basis}",
            ),
            number(
                "family_value", f"FG_Avg_Indicator_{basis}", f"FG_Data_FG_Avg_Indicator_{basis}"
            ),
            number("family_numerator", f"FG_Avg_Num_{basis}", f"FG_Data_FG_Avg_Num_{basis}"),
            number("family_denominator", f"FG_Avg_Den_{basis}", f"FG_Data_FG_Avg_Den_{basis}"),
        ),
        drop=drop,
    )


MAPPINGS = (
    indicator_values("lgbf_real", "Indicators, real terms", "Real", "LA_Numerator_real"),
    indicator_values(
        "lgbf_cash",
        "Indicators, cash",
        "Cash",
        "LA_Numerator_Cash",
        # Repeated on every row here. Indicator information holds them once.
        drop=(
            "ServiceArea",
            "Title",
            "Category",
            "Unit",
            "Indicators_Information_ServiceArea",
            "Indicators_Information_Title",
            "Indicators_Information_Category",
            "Indicators_Information_Unit",
        ),
    ),
    Mapping(
        source="lgbf_expenditure",
        title="Expenditure",
        model=models.Expenditure,
        unique=("local_authority", "year", "service_area", "service"),
        track=("cash", "real"),
        columns=(
            text("local_authority", "Expenditure_Data_Local_Authority", if_missing=FAIL),
            text("year", "Expenditure_Data_Year", if_missing=FAIL),
            text("service_area", "Expenditure_Data_ServiceAreaAggregate", if_missing=FAIL),
            text("service", "Expenditure_Data_ServiceAreaBreakdown", if_missing=FAIL),
            number("cash", "Expenditure_Data_Expenditure_Cash"),
            number("real", "Expenditure_Data_Expenditure_Real"),
        ),
        drop=("Expenditure_Data_YearIndex",),
    ),
    Mapping(
        source="lgbf_indicator_info",
        title="Indicator information",
        model=models.IndicatorInfo,
        unique=("code",),
        columns=(
            text("code", "Code", if_missing=FAIL),
            text("title", "Title"),
            text("service_area", "ServiceArea"),
            text("family_grouping", "FamilyGrouping"),
            text("category", "Category"),
            text("measure_type", "MeasureType"),
            text("unit", "Unit"),
            text("ranking_type", "Ranking_Type"),
            text("series_break", "SeriesBreak"),
            text("series_break_text", "SeriesBreakText"),
            text("number_format", "NumberFormat"),
            text("change_format", "%ChangeFormat"),
            text("numerator_title", "Numerator_Title"),
            text("numerator_format", "Num_NumberFormat"),
            text("denominator_title", "Denominator_Title"),
            text("denominator_format", "Den_NumberFormat"),
            text("reporting_period", "ReportingPeriod"),
            text("publication_frequency", "FrequencyPublication"),
        ),
    ),
    Mapping(
        source="lgbf_metadata",
        title="Indicator metadata",
        model=models.IndicatorMetadata,
        unique=("code",),
        columns=(
            text("code", "Indicator Code", if_missing=FAIL),
            text("title", "Indicator Title"),
            text("data_source", "Data Source"),
            text("indicator_type", "Indicator Type"),
            text("unit", "Indicator Unit"),
            text("reporting_period", "Reporting Period"),
            text("frequency", "Frequency"),
            text("base_year", "Base Year"),
            text("most_recent_year", "Most Recent Year"),
            text("ranking_type", "Ranking Type"),
            text("description", "Description of Indicator"),
            text("continuity", "Continuity of the data"),
            text("notes", "Additional Notes"),
            text("numerator_link", "Link indicator/numerator"),
            text("denominator_link", "Link Denominator"),
            text("last_updated", "Last update"),
            text("family_group_type", "Family Group"),
        ),
    ),
    Mapping(
        source="lgbf_changelog",
        title="Published corrections",
        model=models.Correction,
        columns=(
            text("code", "Indicator Code", if_missing=FAIL),
            text("local_authority", "LocalAuthority", if_missing=FAIL),
            text("year", "Year", if_missing=FAIL),
            number("new_value", "Indicator new value"),
            number("old_value", "Indicator old value"),
            number("new_numerator", "Numerator new value"),
            number("old_numerator", "Numerator old value"),
            number("new_denominator", "Denominator new value"),
            number("old_denominator", "Denominator old value"),
        ),
    ),
)

BY_SOURCE = {mapping.source: mapping for mapping in MAPPINGS}
