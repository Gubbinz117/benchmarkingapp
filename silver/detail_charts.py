"""The Detail tab's charts, drawn on the server as plain HTML and SVG: no scripts.

Three, one for each of the tab's tables: the council against the group, part by part (a dot for the
council on the group's range, with both medians); the councils side by side for one part (bars);
and the council over time against the group (the council page's line chart). Colours are by what a
mark is (`.k-council` and so on in `app.css`), never by rank, and every mark has a tooltip.
"""

from html import escape

from core.linechart import line_chart

from .compare import Series
from .formats import format_number
from .templatetags.indicators import figure

PATTERNS = {"share": "0.0%", "pounds": "£#,##0"}


def scale(values) -> tuple[float, float]:
    found = [value for value in values if value is not None]
    if not found:
        return 0.0, 1.0
    low, high = min(0.0, min(found)), max(0.0, max(found))
    return low, (high if high > low else low + 1)


def drill(link) -> str:
    """A row that opens its figure over time (`silver/drill.py`, `core/drill.js`)."""
    return f' data-drill="{escape(link)}"' if link else ""


def place(value, low, high) -> str:
    return f"{(value - low) / (high - low) * 100:.2f}%"


def against(rows: list[dict], council: str, unit: str, show=None, each=False) -> str:
    """Each part: the group's range as a band, the medians as ticks and the council as a dot.
    `show` writes a figure; by default as the Detail tab does, by `unit`. With `each`, every row
    has its own scale, for parts of very different sizes (a cost's): the figures are beside them.
    """
    show = show or (lambda value: figure(value, unit))
    low, high = scale(
        value
        for row in rows
        for value in (row["council"], row["group"], row["scotland"], row["low"], row["high"])
    )
    lines = []
    for row in rows:
        if each:
            low, high = scale(row[key] for key in ("council", "group", "scotland", "low", "high"))
        marks = []
        if row["low"] is not None and row["high"] is not None:
            left, right = place(row["low"], low, high), place(row["high"], low, high)
            tip = f"Group's range: {show(row['low'])} to {show(row['high'])}"
            marks.append(
                f'<span class="range" style="left:{left};width:calc({right} - {left})" '
                f'title="{escape(tip)}"></span>'
            )
        for key, kind, name in (
            ("scotland", "scotland", "Scotland median"),
            ("group", "family", "Group median"),
            ("council", "council", council),
        ):
            if row[key] is not None:
                tip = f"{name}: {show(row[key])}"
                marks.append(
                    f'<span class="mark k-{kind}" style="left:{place(row[key], low, high)}" '
                    f'title="{escape(tip)}"></span>'
                )
        lines.append(
            f'<div class="dot-row"{drill(row.get("drill"))}>'
            f'<span class="what">{escape(row["label"])}</span>'
            f'<span class="track">{"".join(marks)}</span>'
            f'<span class="value">{escape(show(row["council"]))}</span></div>'
        )
    return f'<div class="dot-chart">{"".join(lines)}</div>'


def bars(rows: list[tuple[str, float | None, bool]], medians, unit: str, show=None) -> str:
    """The councils from highest to lowest, the chosen one marked, with the medians as lines."""
    show = show or (lambda value: figure(value, unit))
    known = sorted((row for row in rows if row[1] is not None), key=lambda row: -row[1])
    low, high = scale([row[1] for row in known] + [value for _, value, _ in medians])
    lines = []
    for council, value, own, *link in known:
        left, right = place(min(0.0, value), low, high), place(max(0.0, value), low, high)
        lines.append(
            f'<div class="bar-row{" own" if own else ""}"{drill(link[0] if link else "")}>'
            f'<span class="what">{escape(council)}</span>'
            f'<span class="track"><span class="bar{" k-council" if own else ""}" '
            f'style="left:{left};width:calc({right} - {left})" '
            f'title="{escape(council)}: {escape(show(value))}"></span>'
            + "".join(
                f'<span class="median k-{kind}" style="left:{place(middle, low, high)}" '
                f'title="{escape(name)}: {escape(show(middle))}"></span>'
                for name, middle, kind in medians
                if middle is not None
            )
            + f'</span><span class="value">{escape(show(value))}</span></div>'
        )
    missing = [council for council, value, *_ in rows if value is None]
    note = f"<p><small>No figure for {escape(', '.join(missing))}.</small></p>" if missing else ""
    return f'<div class="bar-chart">{"".join(lines)}</div>{note}'


def over_time(times, council, own, group, scotland, band, unit, title, pattern="") -> str:
    """The council page's line chart: the council, both medians and the group's range."""
    if unit == "percent":  # the chart's formats read 0.18 as 18%
        own, group, scotland = (
            [None if v is None else v / 100 for v in s] for s in (own, group, scotland)
        )
        band = [(None if a is None else a / 100, None if b is None else b / 100) for a, b in band]
    shown_unit = "share" if unit == "percent" else unit
    show = (lambda v: format_number(v, pattern)) if pattern else (lambda v: figure(v, shown_unit))
    pattern = pattern or PATTERNS.get(shown_unit) or "#,##0.##"
    series = [
        Series(council, "council", own),
        Series("Group median", "family", group),
        Series("Scotland median", "scotland", scotland),
    ]
    return line_chart(
        times, series, show, pattern, title, band=band,
        band_label="Group's range",
    )  # fmt: skip


def pairs(rows: list[dict], council: str, show) -> str:
    """Each part of a cost as two bars, the council's and the group median's, all on one scale, so
    the parts' sizes compare as they are. Rows need label, council and group."""
    low, high = scale(v for row in rows for v in (row["council"], row["group"]))
    zero = place(0.0, low, high)
    lines = []
    for row in rows:
        lines.append(f'<div class="pair-part">{escape(row["label"])}</div>')
        for name, value, kind in (
            (council, row["council"], "council"),
            ("Group median", row["group"], "family"),
        ):
            if value is None:
                bar, shown = "", "No figure"
            else:
                left, right = place(min(0.0, value), low, high), place(max(0.0, value), low, high)
                bar = (
                    f'<span class="bar k-{kind}" style="left:{left};width:calc({right} - {left})" '
                    f'title="{escape(name)}: {escape(show(value))}"></span>'
                )
                shown = show(value)
            lines.append(
                f'<div class="bar-row pair-row"{drill(row.get("drill"))}>'
                f'<span class="what">{escape(name)}</span>'
                f'<span class="track"><span class="zero" style="left:{zero}"></span>{bar}</span>'
                f'<span class="value">{escape(shown)}</span></div>'
            )
    return f'<div class="bar-chart pairs">{"".join(lines)}</div>'
