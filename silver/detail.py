"""The Detail tab: the source data behind an LGBF indicator, broken down and compared.

The tables behind an indicator are the ones its rebuild reads (`rebuilds.CHECKS`): a proved link,
never a guess. Cost indicators also have council spending (`spending.py`, its own page). A table's
figures keep the table's own periods. Comparisons are medians we calculate from the councils'
figures (user's rule), never a publisher's average.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from statistics import median

from core.models import CouncilGroup

from . import layer
from .models import SourceTable, SourceValue
from .periods import shown
from .rebuilds import CHECKS

ALL = ""  # a breakdown not split: its total rows, which leave it out or name a total
MOST_COLUMNS = 12  # breakdown values shown across; more is unreadable
MOST_PERIODS = 10


def rebuilds_of(code: str) -> list:
    return [item for checks in CHECKS.values() for item in checks if item.indicator == code]


def tables_behind(code: str) -> list[SourceTable]:
    keys = list(dict.fromkeys(item.table for item in rebuilds_of(code) if item.table))
    found = {
        table.key: table for table in SourceTable.objects.filter(key__in=keys, row_count__gt=0)
    }
    # Population is only what a figure is divided by: the source's own detail comes first.
    keys.sort(key=lambda key: key.startswith("nrs."))
    return [found[key] for key in keys if key in found]


def starting_measures(code: str, table: SourceTable) -> tuple[str, str]:
    """What to show first: the rebuild's own numerator and denominator where it names them."""
    for item in rebuilds_of(code):
        if item.table == table.key and item.shows:
            return item.shows
        if item.table == table.key and item.parts:
            return item.parts[0], item.parts[1]
    return next(iter(table.measures), ""), ""


# Groups of councils to compare with.


def groups(user, code: str | None, council: str) -> list[tuple[str, str, list[str]]]:
    """[(key, label, councils)]: the council's family group, all councils and the person's own.
    With no indicator, the family group is the one in the council's newest LGBF figure."""
    values = layer.values(user).exclude(value=None)
    if code:
        values = values.filter(code=code)
    own = values.filter(local_authority=council).exclude(family_group="").order_by("-year").first()
    if own is not None and not code:
        values = values.filter(code=own.code)
    everyone = sorted(set(values.values_list("local_authority", flat=True)))
    found = []
    if own is not None:
        family = values.filter(year=own.year, family_group=own.family_group)
        members = sorted(set(family.values_list("local_authority", flat=True)))
        found.append(("family", f"Family group {own.family_group}", members))
    found.append(("all", "All councils", everyone))
    for group in CouncilGroup.objects.filter(owner=user):
        members = sorted(set(group.councils) & set(everyone) | {council})
        found.append((f"g{group.pk}", group.name, members))
    return found


def middle(figures) -> float | None:
    figures = [figure for figure in figures if figure is not None]
    return median(figures) if figures else None


# A table's figures.


@dataclass
class Choice:
    table: SourceTable
    measure: str
    per: str = ""  # another measure to divide by: the figure becomes a share
    split: str = ""  # the breakdown to show across, or none
    fixed: dict = field(default_factory=dict)  # {other breakdown: its value, or ALL}
    period: str = ""


def rows_of(table: SourceTable, measures, period: str = "", council: str = "", during=()):
    rows = SourceValue.objects.filter(
        table=table, area_type="council", measure__in=[m for m in measures if m]
    ).exclude(value=None)
    if period:
        rows = rows.filter(period=period)
    if council:
        rows = rows.filter(area=council)
    if during:
        rows = rows.filter(period__in=during)
    return rows.values_list("area", "period", "measure", "dims", "value")


def breakdowns(table: SourceTable, rows) -> dict[str, dict]:
    """Each breakdown in these rows: its values, and whether any row leaves it out (a total)."""
    found: dict[str, dict] = {}
    for _, _, _, dims, _ in rows:
        for name in table.dims:
            item = found.setdefault(name, {"values": set(), "total": False})
            if name in dims and dims[name] not in table.dims[name].get("totals", []):
                item["values"].add(dims[name])
            else:
                item["total"] = True
    for name, item in found.items():
        order = table.dims[name].get("values", [])
        item["values"] = sorted(
            item["values"], key=lambda v: (v not in order, order.index(v) if v in order else 0, v)
        )
    return {name: item for name, item in found.items() if item["values"]}


def settle(choice: Choice, found: dict[str, dict]) -> Choice:
    """Fill in what wasn't chosen: other breakdowns at their total, or their newest value."""
    if choice.split not in found:
        choice.split = ""
    for name, item in found.items():
        if name == choice.split:
            continue
        value = choice.fixed.get(name)
        if value == ALL and item["total"] or value in item["values"]:
            continue
        choice.fixed[name] = ALL if item["total"] else item["values"][-1]
    return choice


def place(choice: Choice, dims: dict) -> str | None:
    """Where a row goes across: its split value, ALL with no split, or None if it isn't wanted."""
    totals = {name: spec.get("totals", []) for name, spec in choice.table.dims.items()}
    for name, value in choice.fixed.items():
        if name == choice.split:
            continue
        there = dims.get(name)
        if value == ALL:
            if there is not None and there not in totals.get(name, []):
                return None
        elif there != value:
            return None
    if not choice.split:
        return ALL
    there = dims.get(choice.split)
    return None if there is None or there in totals.get(choice.split, []) else there


def figures(choice: Choice, rows) -> dict[tuple[str, str], dict[str, float]]:
    """{(council, period): {across: figure}}, as a share of `per` where one is chosen."""
    top: dict = defaultdict(dict)
    bottom: dict = defaultdict(dict)
    for area, period, measure, dims, value in rows:
        across = place(choice, dims)
        if across is None:
            continue
        if measure == choice.measure:
            top[area, period][across] = value
        if choice.per and measure == choice.per:
            bottom[area, period][across] = value
    if not choice.per:
        return dict(top)
    return {
        key: {
            across: value / bottom[key][across]
            for across, value in found.items()
            if bottom.get(key, {}).get(across)
        }
        for key, found in top.items()
    }


def periods(table: SourceTable, measure: str) -> list[str]:
    found = SourceValue.objects.filter(table=table, area_type="council", measure=measure)
    return sorted(set(found.values_list("period", flat=True)), reverse=True)


def label(table: SourceTable, name: str, value: str) -> str:
    if value == ALL:
        return "All"
    names = table.dims.get(name, {}).get("names", {})
    return names.get(value) or value.replace("_", " ").capitalize()


def measure_title(table: SourceTable, measure: str) -> str:
    """A measure's name. "Personal and social: concern" is "Concern": the same measure is given
    for every area, and the area is chosen beside it."""
    title = table.measures.get(measure, {}).get("title") or measure.replace("_", " ")
    if ": " in title and table.dims:
        title = title.split(": ", 1)[1]
    return title[:1].upper() + title[1:]


SHARE, PERCENT, POUNDS = "share", "percent", "pounds"


def describe(table: SourceTable, choice: Choice, unit: str) -> str:
    """ "Concern as a share of assessed", "Delayed bed days"."""
    what = measure_title(table, choice.measure)
    if choice.per:
        what += f" {'as a share of' if unit == SHARE else 'per'} "
        what += measure_title(table, choice.per).lower()
    return what


def unit_of(table: SourceTable, choice: Choice, got: dict) -> str:
    """How to show the figures: a share (0.18 as 18.0%), a percentage as given, pounds or a number.
    One measure over another is a share only if every figure is at most one: days per repair isn't.
    """
    if choice.per:
        values = [value for found in got.values() for value in found.values()]
        return SHARE if values and max(values) <= 1.0001 else ""
    unit = table.measures.get(choice.measure, {}).get("unit", "")
    return {"fraction": SHARE, "percent": PERCENT, "pounds": POUNDS}.get(unit, "")


def view(
    user, code: str, choice: Choice, council: str, members: list[str], col: str = "",
    charts: bool = False, link=None,
) -> dict:  # fmt: skip
    """What the page shows: the council within, councils across, and the council over time.
    `link(council, across, period)` gives a figure's drill-through (`drill.py`)."""
    link = link or (lambda *_: "")
    table = choice.table
    every = periods(table, choice.measure)
    choice.period = choice.period if choice.period in every else (every[0] if every else "")
    rows = list(rows_of(table, (choice.measure, choice.per), choice.period))
    found = breakdowns(table, rows)
    settle(choice, found)
    got = figures(choice, rows)
    columns = found[choice.split]["values"] if choice.split else [ALL]
    shown_columns = columns[:MOST_COLUMNS]
    everyone = sorted({area for area, _ in got})

    def at(area, across):
        return got.get((area, choice.period), {}).get(across)

    within = [
        {
            "label": label(table, choice.split, across),
            "council": at(council, across),
            "group": middle(at(area, across) for area in members),
            "low": min((v for a in members if (v := at(a, across)) is not None), default=None),
            "high": max((v for a in members if (v := at(a, across)) is not None), default=None),
            "scotland": middle(at(area, across) for area in everyone),
            "drill": link(council, across, choice.period),
        }
        for across in columns
    ]
    across = [
        {
            "council": area,
            "own": area == council,
            "cells": [(at(area, c), link(area, c, choice.period)) for c in shown_columns],
        }
        for area in members
    ]
    footer = [
        ("Group median", [middle(at(a, c) for a in members) for c in shown_columns]),
        ("Scotland median", [middle(at(a, c) for a in everyone) for c in shown_columns]),
    ]
    lately = every[:MOST_PERIODS][::-1]
    history = figures(choice, rows_of(table, (choice.measure, choice.per), council=council))
    over_time = [
        {
            "label": label(table, choice.split, column),
            "cells": [
                (history.get((council, period), {}).get(column), link(council, column, period))
                for period in lately
            ],
        }
        for column in columns
    ]
    unit = unit_of(table, choice, got)
    col = col if col in shown_columns else shown_columns[0]
    drawn = {}
    if charts:
        drawn = draw(choice, council, members, everyone, within, col, lately, unit, at, link)
    return {
        **drawn,
        "col": col,
        "col_options": [(c, label(table, choice.split, c)) for c in shown_columns],
        "col_label": label(table, choice.split, col) if choice.split else "",
        "period_shown": shown(choice.period, table.period_kind),
        "periods": [(period, shown(period, table.period_kind)) for period in every],
        "breakdowns": [
            {
                "name": name,
                "title": table.dims[name].get("title") or name,
                "options": ([(ALL, "All")] if item["total"] else [])
                + [(value, label(table, name, value)) for value in item["values"]],
                "chosen": choice.fixed.get(name, ALL),
            }
            for name, item in found.items()
        ],
        "split_title": table.dims.get(choice.split, {}).get("title", "") if choice.split else "",
        "within": within,
        "columns": [label(table, choice.split, c) for c in shown_columns],
        "more_columns": len(columns) - len(shown_columns),
        "across": across,
        "footer": footer,
        "times": [shown(period, table.period_kind) for period in lately],
        "over_time": over_time,
        "unit": unit,
        "what": describe(table, choice, unit),
        "count": len(everyone),
    }


def draw(choice, council, members, everyone, within, col, lately, unit, at, link) -> dict:
    """The three charts, for the chart view."""
    from . import detail_charts

    table = choice.table
    history = figures(choice, rows_of(table, (choice.measure, choice.per), during=lately))

    def then(area, period):
        return history.get((area, period), {}).get(col)

    in_group = [[then(a, p) for a in members] for p in lately]
    title = measure_title(table, choice.measure)
    return {
        "chart_within": detail_charts.against(within, council, unit),
        "chart_across": detail_charts.bars(
            [
                (area, at(area, col), area == council, link(area, col, choice.period))
                for area in members
            ],
            [
                ("Group median", middle(at(a, col) for a in members), "family"),
                ("Scotland median", middle(at(a, col) for a in everyone), "scotland"),
            ],
            unit,
        ),
        "chart_time": detail_charts.over_time(
            [shown(p, table.period_kind) for p in lately],
            council,
            [then(council, p) for p in lately],
            [middle(found) for found in in_group],
            [middle(then(a, p) for a in {area for area, _ in history}) for p in lately],
            [
                (min(f), max(f)) if (f := [v for v in found if v is not None]) else (None, None)
                for found in in_group
            ],
            unit,
            title,
        ),
    }
