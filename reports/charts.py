"""Charts as plain SVG, so they print sharply and need no scripts."""

import math
from html import escape

GRID, INK, FONT = "#e6e6e6", "#333", 2.9  # font size in mm
SMALLEST = 2.1  # for the labels along the bottom, before any are left out
LETTERS = {"%": 0.9, "£": 0.6, "m": 0.95, "w": 0.85} | dict.fromkeys(".,-’' il()", 0.33)
MAX_POINTS = 500
MUTED, GOOD, BAD = "#5f5f5f", "#2f8f2f", "#d02a2a"
SMOOTHING = 0.7


def width_of(text: str) -> float:
    """Roughly how wide text is, for its size."""
    return sum(LETTERS.get(letter, 0.6) for letter in text)


def words(x: float, y: float, text: str, anchor="start", size=FONT, weight=400, color=INK) -> str:
    return (
        f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size:.2f}" text-anchor="{anchor}" '
        f'font-weight="{weight}" fill="{color}">{escape(text)}</text>'
    )


def dot(x: float, y: float, color: str, radius=1.2) -> str:
    """A point with a white edge, so it stands out from its line."""
    return (
        f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{radius}" fill="{color}" '
        'stroke="#fff" stroke-width=".4"/>'
    )


def canvas(width: float, height: float, parts: list[str], name="chart") -> str:
    return (
        f'<svg class="{name}" viewBox="0 0 {width:.2f} {height:.2f}" width="{width:.2f}mm" '
        f'height="{height:.2f}mm" role="img">{"".join(parts)}</svg>'
    )


def ticks(low: float, high: float, wanted: int = 6) -> list[float]:
    """Round numbers covering low to high."""
    if high <= low:
        high = low + (abs(low) or 1)
    rough = (high - low) / wanted
    size = 10 ** math.floor(math.log10(rough))
    step = next(size * n for n in (1, 2, 5, 10) if size * n >= rough * 0.999)
    first = math.floor(low / step + 1e-9)
    last = math.ceil(high / step - 1e-9)
    return [round(step * n, 10) for n in range(first, last + 1)]


def curve(points: list[tuple[float, float]], top: float, bottom: float) -> str:
    """A gently smoothed line through every point, kept between top and bottom.

    A centripetal Catmull-Rom spline, which follows sudden jumps without loops.
    """
    path = f"M{points[0][0]:.2f},{points[0][1]:.2f}"
    if len(points) < 3:
        return path + "".join(f"L{x:.2f},{y:.2f}" for x, y in points[1:])
    gaps = [math.dist(a, b) ** 0.5 for a, b in zip(points, points[1:], strict=False)]
    before, after = [points[0]], []  # the handles on either side of each point
    for n in range(1, len(points) - 1):
        one, two = gaps[n - 1], gaps[n]
        handles = []
        for near, far, way in ((one, two, 1), (two, one, -1)):
            handle = []
            for axis in (0, 1):
                here = points[n][axis]
                pull = two**2 * (points[n - 1][axis] - here) - one**2 * (points[n + 1][axis] - here)
                handle.append(here + way * SMOOTHING * pull / (3 * far * (near + far)))
            handles.append((handle[0], min(max(handle[1], top), bottom)))
        before.append(handles[0])
        after.append(handles[1])
    # The first and last stretch have one handle each, so use it at both ends.
    after.insert(0, before[1])
    before.append(after[-1])
    for n in range(1, len(points)):
        (a, b), (c, d), (x, y) = after[n - 1], before[n], points[n]
        path += f"C{a:.2f},{b:.2f} {c:.2f},{d:.2f} {x:.2f},{y:.2f}"
    return path


def runs(values: list) -> list[list[int]]:
    """Positions of unbroken stretches, so a gap in the data is a gap in the line."""
    found, current = [], []
    for position, value in enumerate(values):
        if value is None:
            if current:
                found.append(current)
            current = []
        else:
            current.append(position)
    return [*found, current] if current else found


def chart_svg(
    labels,
    series,
    width,
    height,
    kind="area",
    low=None,
    high=None,
    show=lambda marks: [f"{mark:g}" for mark in marks],
    dashed=(),
    legend=True,
    ends=None,
    band=None,
) -> str:
    """`series` is [(values, label, colour)]. Sizes are in mm. `show` writes the axis labels.

    `ends` writes the latest value of each line, next to where it ends. `band` is [(low, high)]
    for each point, such as the range of a group: a grey band behind lines, or a whisker beside
    each column. Kind "columns" draws the first series as columns and the others as ticks.
    """
    labels, width, height = labels[:MAX_POINTS], max(width, 10), max(height, 10)
    series = [(list(values[:MAX_POINTS]), label, color) for values, label, color in series]
    band = [(None, None)] * len(labels) if band is None else list(band[:MAX_POINTS])
    numbers = [v for values, _, _ in series for v in values if v is not None]
    numbers += [v for pair in band for v in pair if v is not None]
    if not labels or not numbers:
        return ""
    least, most = min(numbers), max(numbers)
    if low is None:
        # Start at 0, so that small changes don't look big.
        low = 0
    # A fixed axis still stretches to fit, because a flattened line would mislead.
    wanted = min(max(height / 8, 5), 10)
    marks = ticks(min(low, least), max(0 if high is None else high, most), wanted)
    low, high = marks[0], marks[-1]

    names = show(marks)
    top = FONT * 2.2 if legend else FONT
    letters = max(width_of(label) for label in labels)
    longest = letters * FONT
    left = max(max(width_of(name) for name in names) * FONT + 2, longest / 2)
    right, bottom = width - max(longest / 2, FONT * 0.5), height - FONT * 2
    latest = [values[-1] for values, _, _ in series]
    if ends and kind != "bar":
        room = [width_of(ends(value)) for value in latest if value is not None]
        right = min(right, width - max(room, default=0) * FONT * 1.1 - 3)
    if kind in ("bar", "columns"):
        slot = (right - left) / len(labels)
        places = [left + slot * (n + 0.5) for n in range(len(labels))]
    else:
        gap = (right - left) / max(1, len(labels) - 1)
        places = [left + gap * n for n in range(len(labels))]

    def level(value):
        return bottom - (value - low) / (high - low) * (bottom - top)

    out = [
        f'<svg class="chart" viewBox="0 0 {width:.2f} {height:.2f}" width="{width:.2f}mm" '
        f'height="{height:.2f}mm" font-size="{FONT}" font-weight="600" fill="{INK}" role="img">'
    ]
    for mark, name in zip(marks, names, strict=True):
        y = level(mark)
        out.append(
            f'<path d="M{left:.2f},{y:.2f}H{right:.2f}" stroke="{GRID}" stroke-width=".25"/>'
            f'<text x="{left - 1.5:.2f}" y="{y + FONT * 0.35:.2f}" text-anchor="end">'
            f"{escape(name)}</text>"
        )
    # Make the labels smaller if that fits them all in. Otherwise leave some out.
    # As if there were at least 10, so that charts of the same size have the same labels.
    room = (right - left) / max(9, len(labels) - (kind not in ("bar", "columns"))) - 0.8
    small = min(FONT, max(SMALLEST, room / letters)) if letters else FONT
    every = max(1, math.ceil(letters * small / max(room, 0.1) - 0.001))
    shown = list(range(len(labels) - 1, -1, -every))
    if len(shown) > 1:
        shown[-1] = 0  # always show where it starts
    for position in shown:
        out.append(
            f'<text x="{places[position]:.2f}" y="{height - FONT * 0.5:.2f}" '
            f'font-size="{small:.2f}" text-anchor="middle">{escape(labels[position])}</text>'
        )

    base = level(0) if low < 0 < high else level(low)
    if kind == "columns":
        out += columns(series, band, places, slot, level, base, labels, dashed)
        series_drawn = []
    else:
        out += band_path(band, places, level, top, bottom)
        series_drawn = series
    for order, (values, _, color) in enumerate(series_drawn):
        if kind == "bar":
            bar = slot * 0.75 / len(series)
            for place, value in zip(places, values, strict=True):
                if value is not None:
                    x = place - slot * 0.375 + bar * order
                    y = level(value)
                    out.append(
                        f'<rect x="{x:.2f}" y="{min(y, base):.2f}" width="{bar:.2f}" '
                        f'height="{max(abs(base - y), 0.1):.2f}" fill="{color}"/>'
                    )
            continue
        for run in runs(values):
            points = [(places[n], level(values[n])) for n in run]
            if len(points) == 1:
                x, y = points[0]
                out.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r=".8" fill="{color}"/>')
                continue
            path = curve(points, top, bottom)
            if kind == "area" and order == 0:
                out.append(
                    f'<path d="{path}L{points[-1][0]:.2f},{base:.2f}H{points[0][0]:.2f}Z" '
                    f'fill="{color}" fill-opacity=".5"/>'
                )
            # A line into a dashed year is dashed. Draw each stretch from the same curve.
            pieces = path.split("C")
            for at, piece in stretches(pieces, points, [labels[n] in dashed for n in run]):
                dash = ' stroke-dasharray="2 1.2"' if at else ""
                out.append(
                    f'<path d="{piece}" fill="none" stroke="{color}" stroke-width=".9"{dash}/>'
                )
    if ends and kind == "columns":
        # Beside the last column: the council's value, then the others' in their colours
        x = places[-1] + slot * 0.42
        found = [(level(v), v, n) for n, v in enumerate(latest) if v is not None]
        found.sort()
        spots = apart([y for y, *_ in found], FONT * 1.25, top, bottom)
        for y, (_, value, order) in zip(spots, found, strict=True):
            weight, shade = (400, MUTED) if order else (700, INK)
            out.append(words(x + 1.2, y + FONT * 0.35, ends(value), weight=weight, color=shade))
    elif ends and kind != "bar":
        marks = [(level(v), v, s[2], n) for n, (v, s) in enumerate(zip(latest, series, strict=True))
                 if v is not None]  # fmt: skip
        out += [dot(right, y, color) for y, _, color, _ in reversed(marks)]
        marks.sort()
        # Keep the numbers apart when the lines end close together.
        spots = apart([y for y, *_ in marks], FONT * 1.25, top, bottom)
        for y, (_, value, _, order) in zip(spots, marks, strict=True):
            weight, shade = (400, MUTED) if order else (700, INK)
            out.append(words(right + 2.4, y + FONT * 0.35, ends(value), weight=weight, color=shade))
    if legend:
        x = left
        for _, label, color in series:
            out.append(
                f'<rect x="{x:.2f}" y="{FONT * 0.35:.2f}" width="4" height="1" fill="{color}"/>'
                f'<text x="{x + 5:.2f}" y="{FONT * 1.05:.2f}">{escape(label)}</text>'
            )
            x += 9 + width_of(label) * FONT
    return "".join(out) + "</svg>"


def band_path(band, places, level, top, bottom) -> list[str]:
    """A grey band between low and high, broken where there is no range."""
    out = []
    for run in runs([None if low is None or high is None else 1 for low, high in band]):
        if len(run) < 2:
            continue
        upper = [(places[n], level(band[n][1])) for n in run]
        lower = [(places[n], level(band[n][0])) for n in reversed(run)]
        path = curve(upper, top, bottom) + "L" + curve(lower, top, bottom)[1:] + "Z"
        out.append(f'<path d="{path}" fill="#e4e4e4"/>')
    return out


def columns(series, band, places, slot, level, base, labels, dashed) -> list[str]:
    """The first series as columns, a whisker for the band and the others as ticks."""
    out = []
    values, _, color = series[0]
    wide = slot * 0.5
    for n, place in enumerate(places):
        low, high = band[n]
        if low is not None and high is not None:
            x = place + wide / 2 + slot * 0.08
            y1, y2 = level(high), level(low)
            out.append(
                f'<path d="M{x:.2f},{y1:.2f}V{y2:.2f}M{x - 0.7:.2f},{y1:.2f}h1.4M{x - 0.7:.2f},'
                f'{y2:.2f}h1.4" stroke="#a9a9a9" stroke-width=".3" fill="none"/>'
            )
        if values[n] is not None:
            y = level(values[n])
            faded = ' fill-opacity=".55"' if labels[n] in dashed else ""
            out.append(
                f'<rect x="{place - wide / 2:.2f}" y="{min(y, base):.2f}" width="{wide:.2f}" '
                f'height="{max(abs(base - y), 0.1):.2f}" fill="{color}"{faded}/>'
            )
        for other, _, tick in series[1:]:
            if other[n] is not None:
                y = level(other[n])
                out.append(
                    f'<path d="M{place - wide / 2 - 0.6:.2f},{y:.2f}h{wide + 1.2:.2f}" '
                    f'stroke="#ffffff" stroke-width="1.1"/><path d="M{place - wide / 2 - 0.6:.2f},'
                    f'{y:.2f}h{wide + 1.2:.2f}" stroke="{tick}" stroke-width=".6"/>'
                )
    return out


def stretches(pieces: list[str], points, dashed: list[bool]):
    """Split a path into (is dashed, path) wherever the line style changes."""
    if len(points) != len(pieces) or not any(dashed):
        yield all(dashed[1:]), "C".join(pieces)
        return
    start = 0
    for position in range(1, len(points)):
        last = position == len(points) - 1
        if last or dashed[position + 1] != dashed[position]:
            x, y = points[start]
            segments = "".join(f"C{piece}" for piece in pieces[start + 1 : position + 1])
            yield dashed[position], f"M{x:.2f},{y:.2f}{segments}"
            start = position


def apart(places: list[float], gap: float, top: float, bottom: float) -> list[float]:
    """Move sorted places until they are at least a gap from each other."""
    placed = []
    for place in places:
        placed.append(max(place, placed[-1] + gap) if placed else place)
    extra = [now - wanted for now, wanted in zip(placed, places, strict=True)]
    shift = max(extra, default=0) / 2
    placed = [place - shift for place in placed]
    over = max(0, placed[-1] - bottom) if placed else 0
    return [max(place - over, top + gap * n) for n, place in enumerate(placed)]


def small_svg(labels, values, color, width, height, low=None, high=None, line="") -> str:
    """One line and where it ends, without an axis. With labels, the first and last are shown.

    It fills the height, unless `low` says where the bottom is.
    """
    values, labels = list(values)[-MAX_POINTS:], list(labels)[-MAX_POINTS:]
    numbers = [value for value in values if value is not None]
    if not numbers:
        return ""
    labelled = any(labels)
    foot = FONT * 1.5 if labelled else 0
    edge = 1.6
    least = min(numbers) if low is None else min(low, *numbers)
    most = max(numbers) if high is None else max(high, *numbers)
    span, bottom = (most - least) or 1, max(height - foot - edge * (low is None), edge + 1)

    def level(value):
        return (edge + bottom) / 2 if most == least else (
            bottom - (value - least) / span * (bottom - edge)
        )  # fmt: skip

    gap = (width - 2 * edge) / max(1, len(values) - 1)
    places = [edge + gap * n for n in range(len(values))]
    out = []
    if low is not None:
        out.append(f'<path d="M0,{bottom:.2f}H{width:.2f}" stroke="#c9c9c9" stroke-width=".25"/>')
    for run in runs(values):
        points = [(places[n], level(values[n])) for n in run]
        if len(points) == 1:
            out.append(dot(*points[0], line or color, 0.9))
        else:
            out.append(
                f'<path d="{curve(points, edge, bottom)}" fill="none" stroke="{line or color}" '
                f'stroke-width="{0.5 if height < 12 else 0.8}" stroke-linecap="round"/>'
            )
    last = max(n for n, value in enumerate(values) if value is not None)
    out.append(dot(places[last], level(values[last]), color))
    if labelled:
        y = height - FONT * 0.3
        out.append(words(0, y, labels[0], size=2.6, color=MUTED))
        if len(labels) > 1:
            out.append(words(width, y, labels[-1], "end", size=2.6, color=MUTED))
    return canvas(width, height, out, "chart small")


def rank_svg(labels, ranks, color, width, height, counts=()) -> str:
    """Positions over time, with 1 at the top and the best quarter shaded.

    `counts` is how many were ranked each time, because results can be missing. Places that
    didn't exist are grey.
    """
    labels, ranks = labels[-MAX_POINTS:], list(ranks)[-MAX_POINTS:]
    numbers = [rank for rank in ranks if rank is not None]
    if not numbers:
        return ""
    counts = list(counts)[-MAX_POINTS:] or [None] * len(ranks)
    counts = [None if size is None else max(size, rank or 1)
              for size, rank in zip(counts, ranks, strict=True)]  # fmt: skip
    count = int(max(2, *numbers, *(size for size in counts if size is not None)))
    step = 2 if count <= 10 else max(1, round(count / 4))
    marks = sorted({1, count, *(n for n in range(step, count, step) if count - n > step / 3)})
    left, right = 2 + width_of(str(count)) * FONT, width - 3 - width_of(str(count)) * FONT * 1.2
    top, bottom = 2, height - FONT * 2.2

    def level(rank):
        return top + (rank - 1) / (count - 1) * (bottom - top)

    out = []
    gap = (right - left) / max(1, len(ranks) - 1)
    places = [left + gap * n for n in range(len(ranks))]
    start = 0
    for n, size in enumerate(counts):
        if n + 1 < len(counts) and counts[n + 1] == size:
            continue
        # One block for each stretch with the same number, meeting halfway between the points.
        x = max(left, places[start] - gap / 2)
        wide = min(right, places[n] + gap / 2) - x
        if size and (best := int(size // 4)):
            out.append(
                f'<rect x="{x:.2f}" y="{top - 1.4:.2f}" width="{wide:.2f}" '
                f'height="{level(best + 0.5) - top + 1.4:.2f}" fill="#e6f2e8"/>'
            )
        if size and size < count:
            y = level(size + 0.5)
            out.append(
                f'<rect x="{x:.2f}" y="{y:.2f}" width="{wide:.2f}" '
                f'height="{bottom + 1.4 - y:.2f}" fill="#ededed"/>'
            )
        start = n + 1
    for mark in marks:
        y = level(mark)
        out.append(
            f'<path d="M{left:.2f},{y:.2f}H{right:.2f}" stroke="{GRID}" stroke-width=".25"/>'
        )
        out.append(words(left - 1.5, y + FONT * 0.35, str(mark), "end", color=MUTED))
    for run in runs(ranks):
        path = "L".join(f"{places[n]:.2f},{level(ranks[n]):.2f}" for n in run)
        out.append(
            f'<path d="M{path}" fill="none" stroke="{color}" stroke-width=".8" '
            'stroke-linejoin="round"/>'
        )
    last = max(n for n, rank in enumerate(ranks) if rank is not None)
    for n, rank in enumerate(ranks):
        if rank is not None:
            out.append(dot(places[n], level(rank), color, 1.5 if n == last else 1))
    y = level(ranks[last]) + FONT * 0.42
    out.append(words(places[last] + 2.4, y, f"{ranks[last]:g}", size=FONT * 1.2, weight=700))
    out.append(words(left, height - FONT * 0.4, labels[0], size=2.6, color=MUTED))
    if len(labels) > 1:
        out.append(words(right, height - FONT * 0.4, labels[-1], "end", size=2.6, color=MUTED))
    return canvas(width, height, out)


def shorten(text: str, room: float) -> str:
    """Cut text to a width, at a space if there is one."""
    if width_of(text) <= room:
        return text
    while text and width_of(text) + 0.6 > room:
        text = text.rsplit(" ", 1)[0] if " " in text else text[:-1]
    if text.rfind("(") > text.rfind(")"):
        text = text[: text.rfind("(")]  # not half of a note in brackets
    return text.rstrip(" ,;:-") + "…"


def across_svg(
    items, width, height, color, show, mark="", mark_color="", line=None, line_label="", signs=False
) -> str:
    """Bars from left to right. `items` is [(name, value, rank)], from the top down.

    An item without a value says so. The item called `mark` is picked out. `line` is a value to
    draw a line at. With `signs`, bars above 0 are green and to the right, as better, and the
    others are red and to the left.
    """
    items = list(items)[:MAX_POINTS]
    values = [value for _, value, _ in items if value is not None]
    if signs:
        items = [item for item in items if item[1] is not None]
    if not values:
        return ""
    head, foot = FONT * 1.7 if signs else 0.5, FONT * 1.7 if line is not None else 0.5
    row = min(8, (height - head - foot) / len(items))
    size, thick = min(FONT, row * 0.66), row * 0.6
    ranked = any(rank is not None for _, _, rank in items)
    start = size * 2.2 if ranked else 0
    room = min(
        max(width_of(name) for name, _, _ in items) * size,
        (width - start) * (0.6 if signs else 0.4),
    )
    shown = [
        "No result" if value is None else show(abs(value) if signs else value)
        for _, value, _ in items
    ]
    figures = max(width_of(text) for text in shown) * size + 1.5
    left, right = start + room + 2, width - figures - 1
    below, above = max(0, -min(values)), max(0, *values, line or 0)
    if signs:
        left += figures
        right = min(right, width - width_of("Better") * FONT - 2)
    scale = (right - left) / ((below + above) or 1)
    zero = left + below * scale
    out, end = [], head + row * len(items)
    for n, ((name, value, rank), text) in enumerate(zip(items, shown, strict=True)):
        y = head + row * n
        base, picked = y + row / 2 + size * 0.35, bool(mark) and name == mark
        weight, shade = 700 if picked else 400, MUTED if value is None else INK
        if rank is not None:
            out.append(words(0, base, f"{rank:g}", size=size, color=MUTED))
        label = shorten(name, room / size * 1.1)  # regular text is narrower than width_of says
        side = (start, "start") if signs else (start + room, "end")
        out.append(words(side[0], base, label, side[1], size, weight, shade))
        if value is None:
            out.append(words(width, base, "No result", "end", size=size, color=MUTED))
            continue
        fill = (GOOD if value > 0 else BAD) if signs else mark_color if picked else color
        long = max(abs(value) * scale, 0.15)
        x = zero if value >= 0 else zero - long
        out.append(
            f'<rect x="{x:.2f}" y="{y + (row - thick) / 2:.2f}" width="{long:.2f}" '
            f'height="{thick:.2f}" rx="{min(0.5, long / 2):.2f}" fill="{fill}"/>'
        )
        if not signs:
            out.append(words(width, base, text, "end", size, weight))
        elif value >= 0:
            out.append(words(zero + long + 1.2, base, text, size=size, weight=600))
        else:
            out.append(words(zero - long - 1.2, base, text, "end", size, 600))
    if signs or below:
        out.append(
            f'<path d="M{zero:.2f},{head - 1:.2f}V{end:.2f}" stroke="#777" stroke-width=".3"/>'
        )
    if signs:
        out.append(words(zero - 1.5, FONT, "Worse", "end", weight=600))
        out.append(words(zero + 1.5, FONT, "Better", weight=600))
    if line is not None:
        x, text = zero + line * scale, f"{line_label} {show(line)}".strip()
        half = width_of(text) * FONT / 2
        out.append(
            f'<path d="M{x:.2f},0V{end:.2f}" stroke="{INK}" stroke-width=".35" '
            'stroke-dasharray="1.5 1"/>'
        )
        middle = min(max(x, half), width - half)
        out.append(words(middle, end + FONT * 1.2, text, "middle", color=MUTED))
    return canvas(width, height, out)


def ink_on(color: str) -> str:
    """White or dark, whichever is easier to read on a colour."""
    digits = color.lstrip("#")
    digits = "".join(digit * 2 for digit in digits) if len(digits) < 6 else digits[:6]
    parts = [int(digits[n : n + 2], 16) / 255 for n in (0, 2, 4)]
    light = [p / 12.92 if p <= 0.04 else ((p + 0.055) / 1.055) ** 2.4 for p in parts]
    return INK if 0.2126 * light[0] + 0.7152 * light[1] + 0.0722 * light[2] > 0.3 else "#fff"


def share_svg(parts, width, height) -> str:
    """One bar split by how many there are of each. `parts` is [(name, count, colour)]."""
    parts = [part for part in parts if part[1]]
    if not parts:
        return ""
    least = 5  # wide enough for the number
    thick = min(9, max(3, height - FONT * 1.9))
    space = width - 0.6 * (len(parts) - 1) - least * len(parts)
    total, x, out = sum(count for _, count, _ in parts), 0, []
    for _, count, color in parts:
        wide = least + max(space, 0) * count / total
        out.append(
            f'<rect x="{x:.2f}" y="0" width="{wide:.2f}" height="{thick:.2f}" rx=".8" '
            f'fill="{color}"/>'
        )
        size = min(4, thick * 0.6)
        out.append(
            words(x + 1.6, thick / 2 + size * 0.36, str(count), size=size, weight=700,
                  color=ink_on(color))
        )  # fmt: skip
        x += wide + 0.6
    # Make the names smaller if they don't all fit.
    letters = sum(width_of(name) for name, _, _ in parts)
    size = min(FONT, (width - 6.5 * len(parts)) / letters) if letters else FONT
    x, y = 0, thick + FONT * 1.5
    for name, _, color in parts:
        out.append(
            f'<circle cx="{x + 1.1:.2f}" cy="{y - size * 0.35:.2f}" r="1.1" fill="{color}"/>'
        )
        out.append(words(x + 3.2, y, name, size=size))
        x += 6.5 + width_of(name) * size
    return canvas(width, height, out)
