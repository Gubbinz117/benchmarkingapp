import json
import re
from urllib.parse import urlencode

from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils.text import slugify
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from . import detail, detail_charts, drill, layer, mismatches, prices, spending
from .calculate import SCOTLAND
from .enrich import save_edits
from .formats import format_number
from .models import Indicator, IndicatorEdit, SourceCheck
from .periods import shown
from .properties import AIM, PROPERTIES, SECTIONS, SUGGEST, defaults, read_property
from .templatetags.indicators import figure

BASES = {"real": "Real terms", "cash": "Cash"}
BY_NAME = {item.name: item for item in PROPERTIES}
VIEWS = {slugify(title): (title, items) for title, items in SECTIONS.items()}
MAX_CHANGES = 5000
TOTALS = "#,##0"


def per_what(title: str) -> str:
    """What a cost is divided by, from its title: "Cost per Primary School Pupil"."""
    if found := re.search(r"\bas a (?:%|percentage) of (.+)$", title, re.IGNORECASE):
        return f"Percentage of {found[1]}"
    # The last "per", or two in a row, as in "per child per week".
    found = re.search(r"\bper (\w+ per .+)$", title, re.IGNORECASE)
    found = found or re.search(r".*\bper (.+)$", title, re.IGNORECASE)
    return f"Per {found[1]}" if found else "As the indicator"


def as_text(value) -> str:
    if value is None:
        return ""
    return f"{value:.12g}" if isinstance(value, float) else str(value)


def as_shown(item, value) -> str:
    return Indicator.AIMS.get(value, "") if item.kind == AIM else as_text(value)


def cell(item, indicator, source) -> dict:
    """What the page needs to show and edit one property. `source` is the shared indicator."""
    value = getattr(indicator, item.name)
    edited = item.name in indicator.edited
    return {
        "name": item.name,
        "label": item.label,
        "value": as_text(value),
        "text": as_shown(item, value),
        "edited": edited,
        "source": as_shown(item, getattr(source, item.name)) if edited and source else "",
    }


def shared(codes=None) -> dict[str, Indicator]:
    found = Indicator.objects.filter(owner=None)
    return {item.code: item for item in (found if codes is None else found.filter(code__in=codes))}


def sheet(items, everything) -> dict:
    """What sheet.js needs to know about each column."""
    return {
        item.name: {
            "label": item.label,
            "kind": item.kind,
            "help": item.help,
            "options": list(Indicator.AIMS.items())
            if item.kind == AIM
            else sorted({getattr(i, item.name) for i in everything} - {""})
            if item.kind == SUGGEST
            else [],
        }
        for item in items
    }


@never_cache
def indicator_list(request):
    everything = list(layer.indicators(request.user))
    view = request.GET.get("columns")
    view = view if view in VIEWS else next(iter(VIEWS))
    items = VIEWS[view][1]
    sources = shared()
    return render(
        request,
        "silver/indicator_list.html",
        {
            "rows": [
                (row, [cell(item, row, sources.get(row.code)) for item in items])
                for row in everything
            ],
            "areas": sorted({item.service_area for item in everything if item.service_area}),
            "views": [(key, title) for key, (title, _) in VIEWS.items()],
            "view": view,
            "items": items,
            "sheet": sheet(items, everything),
        },
    )


def address(request, **chosen) -> str:
    """The page's whole address, for deep links: what was asked, and what the page chose for
    itself (such as the person's own council), so a copied link shows the same to anyone."""
    asked = request.GET.copy()
    for key in ("open", "panel"):
        asked.pop(key, None)
    for key, value in chosen.items():
        if value not in (None, ""):
            asked[key] = value
    query = asked.urlencode()
    return request.path + ("?" + query if query else "")


def neighbours(request, indicator) -> dict:
    """The other indicators, to move between without going back to the list."""
    everything = list(layer.indicators(request.user))
    place = next(i for i, item in enumerate(everything) if item.code == indicator.code)
    return {
        "everything": everything,
        "has_spending": bool(spending.costs(indicator.code)),
        "detail_tables": detail.tables_behind(indicator.code),
        "before": everything[place - 1] if place else None,
        "after": everything[place + 1] if place + 1 < len(everything) else None,
    }


@never_cache
def indicator_results(request, code):
    indicator = get_object_or_404(layer.indicators(request.user), code=code)
    basis = request.GET.get("basis")
    basis = basis if basis in BASES else "real"
    results = layer.values(request.user).filter(code=code, price_basis=basis)
    results = results.exclude(value=None)
    years = sorted(results.values_list("year", flat=True).distinct(), reverse=True)
    year = request.GET.get("year")
    year = year if year in years else (years[0] if years else "")
    periods = {
        found.year: found
        for found in results.only("year", "period", "period_kind", "period_basis").order_by()
    }
    rows = sorted(
        results.filter(year=year),
        key=lambda row: (row.scot_rank is None, row.scot_rank, row.local_authority),
    )
    differ = mismatches.notes(code)
    for row in rows:
        row.differs = differ.get((row.local_authority, year), [])
    averages = list(layer.averages(request.user).filter(code=code, price_basis=basis, year=year))
    averages.sort(key=lambda row: (row.group != SCOTLAND, row.group))
    return render(
        request,
        "silver/indicator_results.html",
        {
            "indicator": indicator,
            "bases": BASES.items(),
            "basis": basis,
            "years": [(option, periods.get(option)) for option in years],
            "year": year,
            "period": periods.get(year),
            "periods": periods,
            "rows": rows,
            "averages": averages,
            "address": address(request, basis=basis, year=year),
            **neighbours(request, indicator),
        },
    )


@never_cache
def indicator_spending(request, code):
    """What makes up the cost: the spending lines behind it, for one council."""
    indicator = get_object_or_404(layer.indicators(request.user), code=code)
    around = neighbours(request, indicator)
    basis = request.GET.get("basis")
    results = layer.values(request.user).filter(code=code)
    there = set(results.values_list("price_basis", flat=True).distinct())
    bases = {name: label for name, label in BASES.items() if name in there} or BASES
    basis = basis if basis in bases else next(iter(bases))
    results = results.filter(price_basis=basis)
    councils = sorted(results.values_list("local_authority", flat=True).distinct())
    council = chosen_council(request, councils)
    found, show, across = {}, "each", {}
    multiplier = indicator.numerator_multiplier or 1

    def rates_of(rows):
        return {
            year: multiplier / row.scaled_denominator
            for year, row in rows.items()
            if row.scaled_denominator
        }

    if around["has_spending"] and request.GET.get("drill"):
        return spending_drill(request, indicator, results, basis, council, rates_of)
    if around["has_spending"] and council:
        rows = {row.year: row for row in results.filter(local_authority=council)}
        rates = rates_of(rows)
        if not rates or request.GET.get("show") == "total":
            show = "total"
        found = spending.breakdown(code, council, basis, rates if show == "each" else None)
        found["published"] = [
            (rows[year].value if show == "each" else rows[year].numerator) if year in rows else None
            for year in found["years"]
        ]
        if rates:
            found["shows"] = [("each", per_what(indicator.title)), ("total", "Totals (£000)")]

        def link(area, part, year):
            asked = request.GET.copy()
            for name in ("view", "col", "council", "period", "year"):
                asked.pop(name, None)
            asked.update({"drill": "1", "col": part, "council": area, "period": year})
            return "?" + asked.urlencode()

        def lgbf(area, year):
            query = urlencode({"council": area, "basis": basis, "period": year})
            return reverse("indicator-drill", args=[code]) + "?" + query

        years = found["years"]
        for part in found["parts"]:
            part["pairs"] = [
                (c, link(council, part["title"], y))
                for c, y in zip(part["cells"], years, strict=True)
            ]
        found["sum_pairs"] = [
            (c, link(council, ADDS_UP, y)) for c, y in zip(found["sums"], years, strict=True)
        ]
        found["published_pairs"] = [
            (c, lgbf(council, y)) for c, y in zip(found["published"], years, strict=True)
        ]
        group, options, members = chosen_group(request, code, council)
        across = {
            "groups": [(key, name) for key, name, _ in options],
            "group": group,
            **compare_spending(code, results, members, basis, show, found, request, rates_of),
        }
        for row in across.get("across_rows", []):
            names = [*across["across_titles"], ADDS_UP]
            row["pairs"] = [
                (
                    cell,
                    link(row["council"], names[n], across["year"])
                    if n < len(names)
                    else lgbf(row["council"], across["year"]),
                )
                for n, cell in enumerate(row["cells"])
            ]
        if across.get("across_rows") and request.GET.get("view") != "table":
            pattern = indicator.number_format if show == "each" else TOTALS
            across.update(spending_charts(request, council, found, across, pattern or TOTALS, link))
    return render(
        request,
        "silver/indicator_spending.html",
        {
            "indicator": indicator,
            "councils": councils,
            "council": council,
            "bases": bases.items(),
            "basis": basis,
            "base_year": prices.base_year(),
            "show": show,
            "money": "£000" if show == "total" else "%" if "%" in indicator.number_format else "£",
            "number_format": indicator.number_format if show == "each" else TOTALS,
            **found,
            **across,
            "charts": request.GET.get("view") != "table",
            "switch": switch_links(request),
            "address": address(
                request,
                basis=basis,
                council=council,
                group=across.get("group"),
                year=across.get("year"),
            ),  # fmt: skip
            **around,
        },
    )


def compare_spending(code, results, members, basis, show, found, request, rates_of) -> dict:
    """The same parts of the cost for each council in a group, for one year."""
    years = found.get("years", [])
    year = request.GET.get("year")
    year = year if year in years else (years[0] if years else "")
    if not year:
        return {}
    titles = [part["title"] for part in found["parts"]]
    published = {
        row.local_authority: row for row in results.filter(year=year, local_authority__in=members)
    }
    rows, history = [], {}
    for council in members:
        own = {row.year: row for row in results.filter(local_authority=council)}
        rates = rates_of(own) if show == "each" else None
        if show == "each" and not rates:
            cells = [None] * (len(titles) + 1)
        else:
            theirs = spending.breakdown(code, council, basis, rates)
            at = theirs["years"].index(year) if year in theirs["years"] else None
            by_title = {
                part["title"]: (None if at is None else part["cells"][at])
                for part in theirs["parts"]
            }
            cells = [by_title.get(title) for title in titles]
            cells.append(None if at is None else theirs["sums"][at])
            history[council] = {
                title: dict(zip(theirs["years"], figures, strict=True))
                for title, figures in [(p["title"], p["cells"]) for p in theirs["parts"]]
                + [(ADDS_UP, theirs["sums"])]
            }
        row = published.get(council)
        cells.append(None if row is None else row.value if show == "each" else row.numerator)
        rows.append({"council": council, "cells": cells})
    columns = list(zip(*(row["cells"] for row in rows), strict=True)) if rows else []
    return {
        "year": year,
        "across_titles": titles,
        "across_rows": rows,
        "across_median": [detail.middle(column) for column in columns],
        "history": history,
    }


ADDS_UP = "Adds up to"


def spending_charts(request, council, found, across, pattern, link=None) -> dict:
    """The Detail tab's three charts for the parts of a cost (`detail_charts.py`)."""
    titles, rows, history = across["across_titles"], across["across_rows"], across["history"]
    names = [*titles, ADDS_UP]
    shown = [f"Less {p['title']}" if p["minus"] else p["title"] for p in found["parts"]]
    shown.append(ADDS_UP)
    members = [row["council"] for row in rows]
    by_council = {row["council"]: row["cells"] for row in rows}

    def show(value):
        return format_number(value, pattern)

    within = []
    for at in range(len(names)):
        theirs = [by_council[member][at] for member in members]
        known = [value for value in theirs if value is not None]
        within.append({
            "drill": link(council, names[at], across["year"]) if link else "",
            "label": shown[at], "council": by_council.get(council, [None] * len(names))[at],
            "group": detail.middle(theirs), "scotland": None,
            "low": min(known, default=None), "high": max(known, default=None),
        })  # fmt: skip
    col = request.GET.get("col", ADDS_UP)
    col = col if col in names else ADDS_UP
    at = names.index(col)
    years = found["years"][::-1]
    in_group = [[history.get(m, {}).get(col, {}).get(year) for m in members] for year in years]
    return {
        "col": col,
        "col_options": names,
        "chart_within": detail_charts.pairs(within, council, show),
        "chart_across": detail_charts.bars(
            [
                (m, by_council[m][at], m == council, link(m, col, across["year"]) if link else "")
                for m in members
            ],
            [("Group median", detail.middle(by_council[m][at] for m in members), "family")],
            "",
            show,
        ),
        "chart_time": detail_charts.over_time(
            years,
            council,
            [history.get(council, {}).get(col, {}).get(year) for year in years],
            [detail.middle(found_) for found_ in in_group],
            [None] * len(years),
            [
                (min(f), max(f)) if (f := [v for v in found_ if v is not None]) else (None, None)
                for found_ in in_group
            ],
            "",
            col,
            pattern,
        ),  # fmt: skip
        "times": years,
    }


def chosen_council(request, councils) -> str:
    asked = request.GET.get("council", request.user.council)
    return asked if asked in councils else (councils[0] if councils else "")


def chosen_group(request, code, council) -> tuple[str, list]:
    options = detail.groups(request.user, code, council)
    asked = request.GET.get("group", "family")
    key, _, members = next((item for item in options if item[0] == asked), options[0])
    return key, options, members


def how_made(code: str, tables) -> dict:
    """What the checks found when they rebuilt the indicator from these tables."""
    sources = {table.source for table in tables}
    compared, differ = 0, 0
    for check in SourceCheck.objects.filter(source__in=sources):
        compared += sum(check.compared.get(code, {}).values())
        differ += sum(1 for item in check.differences if item.get("indicator") == code)
    return {"compared": compared, "differ": differ}


@never_cache
def indicator_detail(request, code):
    """The source data behind an indicator, broken down, for one council and across councils."""
    indicator = get_object_or_404(layer.indicators(request.user), code=code)
    around = neighbours(request, indicator)
    tables = around["detail_tables"]
    context = {"indicator": indicator, **around}
    if not tables:
        return render(request, "silver/indicator_detail.html", context)
    table = next((t for t in tables if t.key == request.GET.get("table")), tables[0])
    first, first_per = detail.starting_measures(code, table)
    measure = request.GET.get("measure", first)
    measure = measure if measure in table.measures else first
    per = request.GET.get("per", first_per if "measure" not in request.GET else "")
    per = per if per in table.measures and per != measure else ""
    councils = sorted(
        set(layer.values(request.user).filter(code=code).values_list("local_authority", flat=True))
    )
    council = chosen_council(request, councils)
    group, options, members = chosen_group(request, code, council)
    fixed = {name: request.GET[f"d_{name}"] for name in table.dims if f"d_{name}" in request.GET}
    split = request.GET.get("split")
    charts = request.GET.get("view") != "table"
    if request.GET.get("drill"):
        made = detail.Choice(table, measure, per, split or "", dict(fixed))
        return detail_drill(request, indicator, made, council)

    def show(across):
        made = detail.Choice(
            table, measure, per, across or "", dict(fixed), request.GET.get("period", "")
        )

        def link(area, column, period):
            asked = request.GET.copy()
            for name in ("view", "col", "council", "period", "split"):
                asked.pop(name, None)
            asked.update({"drill": "1", "split": made.split, "col": column})
            asked.update({"council": area, "period": period})
            return "?" + asked.urlencode()

        return made, detail.view(
            request.user, code, made, council, members, request.GET.get("col", ""), charts, link
        )

    choice, found = show(split)
    if split is None and (best := most_values(found)):
        choice, found = show(best)
    return render(
        request,
        "silver/indicator_detail.html",
        {
            **context,
            "tables": tables,
            "table": table,
            "measures": [(key, detail.measure_title(table, key)) for key in table.measures],
            "measure": measure,
            "per": per,
            "councils": councils,
            "council": council,
            "groups": [(key, name) for key, name, _ in options],
            "group": group,
            "split": choice.split,
            "period": choice.period,
            "made": how_made(code, tables),
            "charts": charts,
            "switch": switch_links(request),
            "differs": mismatches.notes(code),
            "address": address(
                request,
                table=table.key,
                measure=measure,
                per=per,
                council=council,
                group=group,
                split=choice.split,
            ),  # fmt: skip
            **found,
        },
    )


@never_cache
def indicator_drill(request, code):
    """One indicator's figure over time, beside the other councils (`drill.py`)."""
    indicator = get_object_or_404(layer.indicators(request.user), code=code)
    results = layer.values(request.user).filter(code=code)
    there = set(results.values_list("price_basis", flat=True).distinct())
    basis = request.GET.get("basis")
    basis = basis if basis in there else ("real" if "real" in there else next(iter(there), ""))
    rows = results.filter(price_basis=basis).values_list(
        "local_authority", "year", "value", "period", "period_kind", "family_group"
    )
    councils = sorted({row[0] for row in rows})
    council = request.GET.get("council", request.user.council)
    council = council if council in councils else ""
    values, labels, families = {}, {}, {}
    for area, year, value, period, kind, family in rows:
        if family:
            families.setdefault(year, {}).setdefault(family, set()).add(area)
        if value is not None:
            values[area, year] = value
        if period and (area == council or year not in labels):
            labels[year] = shown(period, kind)
    pattern = indicator.number_format or "#,##0.##"
    # Every family group as well, so a family group's median can be opened from the Results tab.
    groups = detail.groups(request.user, code, council) if council else []
    if not groups:
        groups = [("all", "All councils", councils)]
    newest = families.get(max(families), {}) if families else {}
    groups += [
        (f"family{name}", f"Family group {name}", sorted(members))
        for name, members in sorted(newest.items())
        if not (council and council in members)
    ]
    context = drill.panel(
        request,
        title=indicator.title,
        subtitle=f"{indicator.sort_code or indicator.code}"
        + (f", {BASES[basis].lower()}" if basis in BASES and "£" in pattern else ""),
        values=values,
        labels=labels,
        council=council,
        groups=groups,
        show=lambda value: format_number(value, pattern),
        pattern=pattern,
        focus=request.GET.get("period", ""),
    )
    return drill.respond(request, context, reverse("indicator", args=[code]))


def detail_drill(request, indicator, choice, council):
    """A figure from the Detail tab, for one part of its breakdown, over time."""
    table = choice.table
    rows = list(detail.rows_of(table, (choice.measure, choice.per)))
    choice = detail.settle(choice, detail.breakdowns(table, rows))
    got = detail.figures(choice, rows)
    col = request.GET.get("col", detail.ALL)
    values = {key: found[col] for key, found in got.items() if col in found}
    unit = detail.unit_of(table, choice, got)
    title = detail.describe(table, choice, unit)
    if choice.split:
        title += f": {detail.label(table, choice.split, col)}"
    held = [
        f"{table.dims[name].get('title') or name}: {detail.label(table, name, value)}"
        for name, value in choice.fixed.items()
        if name != choice.split and name in table.dims
    ]
    context = drill.panel(
        request,
        title=title,
        subtitle=", ".join([table.title, *held]),
        values=values,
        labels={period: shown(period, table.period_kind) for _, period in values},
        council=council,
        groups=detail.groups(request.user, indicator.code, council),
        show=lambda value: figure(value, unit),
        unit=unit,
        focus=request.GET.get("period", ""),
    )
    return drill.respond(request, context, reverse("indicator-detail", args=[indicator.code]))


def spending_drill(request, indicator, results, basis, council, rates_of):
    """One part of a cost, for every council, over the years."""
    part = request.GET.get("col", ADDS_UP)
    each = request.GET.get("show") != "total"
    # Each council's spending takes a while to work out: only the group's, unless it's all of them.
    values = {}
    group, options, members = chosen_group(request, indicator.code, council)
    for area in members:
        rates = rates_of({row.year: row for row in results.filter(local_authority=area)})
        if each and not rates:
            continue
        theirs = spending.breakdown(indicator.code, area, basis, rates if each else None)
        lines = {p["title"]: p["cells"] for p in theirs["parts"]} | {ADDS_UP: theirs["sums"]}
        for year, value in zip(theirs["years"], lines.get(part, []), strict=False):
            if value is not None:
                values[area, year] = value
    pattern = (indicator.number_format if each else TOTALS) or TOTALS
    context = drill.panel(
        request,
        title=f"{indicator.title}: {part.lower() if part == ADDS_UP else part}",
        subtitle="Local Financial Returns, "
        + (per_what(indicator.title).lower() if each else "£000")
        + f", {BASES.get(basis, basis).lower()}",
        values=values,
        labels={},
        council=council,
        groups=options,
        show=lambda value: format_number(value, pattern),
        pattern=pattern,
        focus=request.GET.get("period", ""),
        scotland=group == "all",
    )
    return drill.respond(request, context, reverse("indicator-spending", args=[indicator.code]))


def switch_links(request) -> list[tuple[str, str, bool]]:
    """Chart and Table, each keeping everything else that's chosen."""
    found = []
    for name, value in (("Chart", "chart"), ("Table", "table")):
        asked = request.GET.copy()
        asked["view"] = value
        found.append(
            (name, asked.urlencode(), (request.GET.get("view") == "table") == (value == "table"))
        )
    return found


def most_values(found: dict) -> str:
    """The breakdown to show across at first: the one with most values."""
    readable = [
        item for item in found["breakdowns"] if 2 < len(item["options"]) <= detail.MOST_COLUMNS + 1
    ]
    best = max(readable, key=lambda item: len(item["options"]), default=None)
    return best["name"] if best else ""


@never_cache
def indicator_properties(request, code):
    indicator = get_object_or_404(layer.indicators(request.user), code=code)
    around = neighbours(request, indicator)
    source = shared([code]).get(code)
    return render(
        request,
        "silver/indicator_properties.html",
        {
            "indicator": indicator,
            "sections": [
                (title, [(item, cell(item, indicator, source)) for item in items])
                for title, items in SECTIONS.items()
            ],
            "sheet": sheet(PROPERTIES, around["everything"]),
            **around,
        },
    )


def read_changes(body: bytes) -> list[tuple]:
    """(code, property, text) for each change. No text means going back to the source."""
    try:
        changes = [(str(c["code"]), BY_NAME[c["name"]], c["value"]) for c in json.loads(body)]
    except (ValueError, KeyError, TypeError) as error:
        raise ValueError("The page is out of date. Reload it and try again.") from error
    if len(changes) > MAX_CHANGES:
        raise ValueError(f"Change up to {MAX_CHANGES:,} cells at a time.")
    if any(not isinstance(text, str | None) for _, _, text in changes):
        raise ValueError("The page is out of date. Reload it and try again.")
    return changes


@require_POST
def indicator_edit(request):
    """Save changed cells, all or none, and return what those cells now show."""
    try:
        changes = read_changes(request.body)
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=400)
    codes = {code for code, _, _ in changes}
    # One transaction holds the write lock, so changes sent together can't undo each other.
    with transaction.atomic():
        known = {item.code: item for item in layer.indicators(request.user).filter(code__in=codes)}
        if codes - known.keys():
            return JsonResponse({"error": "That indicator no longer exists."}, status=400)
        saved = IndicatorEdit.objects.filter(owner=request.user, code__in=codes)
        saved = {edit.code: edit.values for edit in saved}
        edits = {code: dict(saved.get(code, {})) for code in codes}
        start = {code: defaults(code) for code in codes}
        undo, wrong = [], []
        for code, item, text in changes:
            before = edits[code].pop(item.name, None)
            edited = item.name in saved.get(code, {})
            undo.append(
                {"code": code, "name": item.name, "value": as_text(before) if edited else None}
            )
            if text is None or text == as_text(start[code][item.name]):
                continue  # same as the source, so keep following it
            try:
                value = read_property(item, text)
            except ValueError as error:
                wrong.append(f"{known[code].sort_code}, {item.label}: {error}")
                continue
            if value != start[code][item.name]:
                edits[code][item.name] = value
        if wrong:
            more = f" And {len(wrong) - 3} more." if len(wrong) > 3 else ""
            return JsonResponse({"error": " ".join(wrong[:3]) + more}, status=400)
        save_edits(
            request.user,
            {code: values for code, values in edits.items() if values != saved.get(code, {})},
        )
    now = {item.code: item for item in layer.indicators(request.user).filter(code__in=codes)}
    sources = shared(codes)
    return JsonResponse(
        {
            "cells": [
                {"code": code, **cell(item, now[code], sources.get(code))}
                for code, item, _ in changes
            ],
            "rows": {
                code: {"problem": item.problem, "edited": bool(item.edited)}
                for code, item in now.items()
            },
            "undo": undo,
        }
    )
