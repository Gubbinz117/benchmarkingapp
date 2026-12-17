"""Charts as plain SVG, so they print sharply and need no scripts."""

import math
from html import escape

GRID, INK, FONT = "#e6e6e6", "#333", 2.9  # font size in mm
SMALLEST = 2.1  # for the labels along the bottom, before any are left out
LETTERS = {"%": 0.9, "£": 0.6, "m": 0.95, "w": 0.85} | dict.fromkeys(".,-’' il()", 0.33)
MAX_POINTS = 500
SMOOTHING = 0.7


def width_of(text: str) -> float:
    """Roughly how wide text is, for its size."""
    return sum(LETTERS.get(letter, 0.6) for letter in text)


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
) -> str:
    """`series` is [(values, label, colour)]. Sizes are in mm. `show` writes the axis labels."""
    labels, width, height = labels[:MAX_POINTS], max(width, 10), max(height, 10)
    series = [(list(values[:MAX_POINTS]), label, color) for values, label, color in series]
    numbers = [v for values, _, _ in series for v in values if v is not None]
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
    if kind == "bar":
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
    room = (right - left) / max(1, len(labels) - (kind != "bar")) - 0.8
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
    for order, (values, _, color) in enumerate(series):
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
    if legend:
        x = left
        for _, label, color in series:
            out.append(
                f'<rect x="{x:.2f}" y="{FONT * 0.35:.2f}" width="4" height="1" fill="{color}"/>'
                f'<text x="{x + 5:.2f}" y="{FONT * 1.05:.2f}">{escape(label)}</text>'
            )
            x += 9 + width_of(label) * FONT
    return "".join(out) + "</svg>"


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
