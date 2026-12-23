"""Drill-through from a figure in a table: that figure over time, beside the other councils.

Every table cell with `data-drill` (`core/static/core/drill.js`) opens one of these in a panel:
a line chart of the council against its group's median, range and Scotland's median, and a
table of the group's councils over the same periods, highest first in the period clicked. The
pages work out the figures as they already do; this only lays them out. Medians are ours,
worked out from the councils' figures (user's rule), never a publisher's average.
"""

from urllib.parse import urlencode

from django.shortcuts import render

from . import detail, detail_charts

MOST_PERIODS = 10


def window(keys: list[str], focus: str) -> list[str]:
    """The latest periods, oldest first, or those up to the one asked about if it's older."""
    keys = sorted(keys)
    end = keys.index(focus) + 1 if focus in keys else len(keys)
    return keys[max(0, end - MOST_PERIODS) : end]


def panel(
    request, *, title: str, subtitle: str, values: dict, labels: dict, council: str,
    groups: list, show, unit: str = "", pattern: str = "", focus: str = "", scotland: bool = True,
) -> dict:  # fmt: skip
    """The panel's context. `values` is {(council, period): figure}, every council's;
    `labels` names the periods; `groups` is [(key, label, members)] as `detail.groups` gives.
    Without `scotland`, `values` holds only the group's councils, so there's no Scotland median."""
    keys = window(list({period for _, period in values}), focus)
    focus = focus if focus in keys else (keys[-1] if keys else "")
    everyone = sorted({area for area, _ in values})
    asked = request.GET.get("group", "family")
    key, group_label, members = next(
        (item for item in groups if item[0] == asked), groups[0] if groups else ("all", "", [])
    )
    if not members:
        key, group_label, members = "all", "All councils", everyone
    if council and council not in members:
        members = sorted({*members, council})
    rows = sorted(
        members,
        key=lambda area: (values.get((area, focus)) is None, -(values.get((area, focus)) or 0)),
    )
    in_group = [[values.get((area, period)) for area in members] for period in keys]
    times = [labels.get(period, period) for period in keys]
    chart = detail_charts.over_time(
        times,
        council or "",
        [values.get((council, period)) for period in keys] if council else [None] * len(keys),
        [detail.middle(found) for found in in_group],
        [
            detail.middle(values.get((area, period)) for area in everyone) if scotland else None
            for period in keys
        ],
        [
            (min(f), max(f)) if (f := [v for v in found if v is not None]) else (None, None)
            for found in in_group
        ],
        unit,
        title,
        pattern,
    )
    here = request.GET.copy()
    here.pop("panel", None)
    links = []
    for item_key, label, _ in groups:
        here["group"] = item_key
        links.append((label, here.urlencode(), item_key == key))

    def text(value):
        return "" if value is None else show(value)

    from reports.pictures import shaded_map

    shown_on_map = {area: values.get((area, focus)) for area in everyone}
    map_svg, map_bands = shaded_map(shown_on_map, show, council)
    map_svg = map_svg.replace(
        'role="img" ',
        f'role="img" aria-label="Map of councils shaded by {title}, {labels.get(focus, focus)}" ',
        1,
    )

    return {
        "title": title,
        "subtitle": subtitle,
        "council": council,
        "chart": chart,
        "times": times,
        "focus_at": keys.index(focus) if focus in keys else -1,
        "focus_label": labels.get(focus, focus),
        "group_label": group_label,
        "map": map_svg if any(v is not None for v in shown_on_map.values()) else "",
        "map_bands": map_bands,
        "group_links": links,
        "rows": [
            {
                "council": area,
                "own": area == council,
                "rank": n if values.get((area, focus)) is not None else "",
                "cells": [text(values.get((area, period))) for period in keys],
            }
            for n, area in enumerate(rows, 1)
        ],
        "footer": [
            ("Group median", [text(detail.middle(f)) for f in in_group]),
        ]
        + [
            (
                f"Scotland median ({len(everyone)} councils)",
                [
                    text(detail.middle(values.get((area, period)) for area in everyone))
                    for period in keys
                ],
            )
        ][: 1 if scotland else 0],
        "page": "?" + urlencode({k: v for k, v in request.GET.items() if k != "panel"}),
    }


def respond(request, context: dict, back: str = ""):
    """Just the panel for the script, or a page of its own."""
    if request.GET.get("panel"):
        return render(request, "silver/drill_panel.html", {**context, "in_panel": True})
    return render(request, "silver/drill_page.html", {**context, "back": back})
