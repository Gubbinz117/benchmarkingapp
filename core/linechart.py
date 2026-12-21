"""Line charts for the pages, as plain SVG drawn on the server: no scripts, sharp at any size.

Colours come from the page's CSS (`.chart .k-council` and so on), so they follow light and dark
mode. Each series has a fixed slot by what it is, never by its rank. Every line is named at its
end, the Scotland line is also dashed, each point has a tooltip, and the page always shows the
same figures as a table, so nothing depends on colour alone.
"""

import math
from html import escape

from silver.formats import format_ticks

WIDTH, HEIGHT = 760, 250
LEFT, RIGHT, TOP, BOTTOM = 56, 190, 12, 28
LINE = 15  # the least room between two end labels
ROOM = 30  # the most characters at a line's end, figure included


def ticks(low: float, high: float, wanted: int = 5) -> list[float]:
    if high == low:
        high = low + (abs(low) or 1)
    raw = (high - low) / wanted
    size = 10 ** math.floor(math.log10(raw))
    for step in (1, 2, 2.5, 5, 10):
        if raw <= step * size:
            size *= step
            break
    first = (low // size) * size
    marks = [round(first, 10)]
    while marks[-1] < high - size * 1e-9:
        marks.append(round(marks[-1] + size, 10))
    return marks


def spread(places: list[float], top: float, bottom: float) -> list[float]:
    """Move end labels apart, keeping their order, so none overlap."""
    order = sorted(range(len(places)), key=lambda i: places[i])
    moved = list(places)
    for before, after in zip(order, order[1:], strict=False):
        moved[after] = max(moved[after], moved[before] + LINE)
    for i in reversed(order):
        moved[i] = min(moved[i], bottom)
        later = [moved[j] for j in order if moved[j] > moved[i]]
        if later and later[0] - moved[i] < LINE:
            moved[i] = later[0] - LINE
    return [max(top, m) for m in moved]


def line_chart(
    labels: list[str], series, show, pattern: str, title: str, axis: tuple = (None, None)
) -> str:
    """`series` are compare.Series. `show` writes one figure; `pattern` is its number format.

    `axis` is the indicator's own (low, high) if it has one. Otherwise the axis starts at 0,
    unless every figure is well above it: then close differences would be squashed flat.
    """
    numbers = [v for s in series for v in s.values if v is not None]
    if not labels or not numbers:
        return ""
    low, high = min(0, min(numbers)), max(0, max(numbers))
    if min(numbers) > 0 and min(numbers) > max(numbers) * 0.6:
        spread_ = max(numbers) - min(numbers) or max(numbers) * 0.1
        low = max(0, min(numbers) - spread_ * 0.5)
    if axis[0] is not None:
        low = min(axis[0], min(numbers))
    if axis[1] is not None:
        high = max(axis[1], max(numbers))
    marks = ticks(low, high)
    marks = [m for m in marks if m >= low - 1e-9] if low > 0 else marks
    low, high = min(low, marks[0]), max(high, marks[-1])
    bottom, right = HEIGHT - BOTTOM, WIDTH - RIGHT
    step = (right - LEFT) / max(len(labels) - 1, 1)

    def x(i):
        return LEFT + (i * step if len(labels) > 1 else (right - LEFT) / 2)

    def y(v):
        return bottom - (v - low) / (high - low) * (bottom - TOP)

    parts = ['<g class="grid">']
    for mark, text in zip(marks, format_ticks(marks, pattern), strict=False):
        parts.append(f'<line x1="{LEFT}" x2="{right}" y1="{y(mark):.1f}" y2="{y(mark):.1f}"/>')
        parts.append(
            f'<text x="{LEFT - 6}" y="{y(mark) + 4:.1f}" text-anchor="end">{escape(text)}</text>'
        )
    every = max(1, round(len(labels) / 8 + 0.49))
    last = len(labels) - 1
    for i, label in enumerate(labels):
        # Every few, and always the last: never one so close to the last that they touch.
        if (i % every == 0 and (i == last or last - i >= every)) or i == last:
            parts.append(
                f'<text x="{x(i):.1f}" y="{HEIGHT - 8}" text-anchor="middle">{escape(label)}</text>'
            )
    parts.append("</g>")
    ends = []
    for slot, item in reversed(list(enumerate(series))):
        kind = f"k-{item.kind} x{item.slot}"
        runs, run = [], []
        for i, v in enumerate(item.values):
            if v is None:
                runs, run = runs + [run] if run else runs, []
            else:
                run.append(i)
        runs += [run] if run else []
        parts.append(f'<g class="series {kind}">')
        for run in runs:
            points = " ".join(f"{x(i):.1f},{y(item.values[i]):.1f}" for i in run)
            parts.append(f'<polyline points="{points}"/>' if len(run) > 1 else "")
        for i, v in enumerate(item.values):
            if v is not None:
                tip = f"{item.label}, {labels[i]}: {show(v)}"
                parts.append(
                    f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="4"><title>'
                    f"{escape(tip)}</title></circle>"
                )
        parts.append("</g>")
        last = max((i for i, v in enumerate(item.values) if v is not None), default=None)
        if last is not None:
            ends.append((slot, item, last))
    places = spread([y(item.values[last]) + 4 for _, item, last in ends], TOP + 8, bottom)
    for (_, item, last), place in zip(ends, places, strict=False):
        figure = show(item.values[last])
        text = f"{shorten(item.label, ROOM - len(figure) - 1)} {figure}"
        weight = ' font-weight="600"' if item.kind == "council" else ""
        parts.append(
            f'<text class="end" x="{right + 8}" y="{place:.1f}"{weight}>{escape(text)}</text>'
        )
    first, latest = labels[0], labels[-1]
    told = "; ".join(
        f"{s.label} {show(s.values[-1])} in {latest}" for s in series if s.values[-1] is not None
    )
    summary = f"Line chart of {title}, {first} to {latest}. {told}. Figures in the table below."
    return (
        f'<svg class="chart" viewBox="0 0 {WIDTH} {HEIGHT}" role="img" '
        f'aria-label="{escape(summary)}">{"".join(parts)}</svg>'
    )


def shorten(text: str, room: int = 26) -> str:
    """Fit an end label: first without what follows a comma (the table says it in full)."""
    room = max(room, 10)
    if len(text) > room and ", " in text:
        text = text.split(", ")[0]
    return text if len(text) <= room else text[: room - 1].rstrip() + "…"
