"""Charts as plain SVG, so they print sharply and need no scripts."""

import math
import re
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


# Chart settings the designer offers, with the defaults that draw charts as they always were.
LOOK = {
    "title": "", "x_title": "", "y_title": "", "text_size": 0, "text_color": "", "grid": "y",
    "grid_color": "", "axis_line": False, "background": "", "legend_at": "top", "curve": "smooth",
    "point_labels": False, "stack": False, "bar_width": 75, "ticks": 0, "x_angle": 0, "colors": [],
}  # fmt: skip
DASHES = {"solid": "", "dash": "2 1.2", "dot": ".25 1", "dashdot": "2 .9 .25 .9", "long": "4 1.5"}
MARKERS = ("none", "circle", "square", "diamond", "triangle", "cross")
PALETTE = ("#5d2381", "#23815d", "#2b4563", "#c25700", "#0f6cbd", "#a4262c", "#7a7a7a", "#8a6d00")


HEX = re.compile(r"#[0-9a-fA-F]{3}([0-9a-fA-F]{3})?")
CHOICES = {"grid": ("y", "x", "both", "none"), "legend_at": ("top", "bottom", "right", "none"),
           "curve": ("smooth", "straight", "steps")}  # fmt: skip
LIMITS = {"text_size": (0, 24), "bar_width": (10, 100), "ticks": (0, 20), "x_angle": (0, 90)}


def clean_look(look) -> dict:
    """Chart settings as LOOK has them, whatever was given: they may come from people's own code."""
    look = look if isinstance(look, dict) else {}
    out = {}
    for name, default in LOOK.items():
        value = look.get(name, default)
        if name in CHOICES:
            value = value if value in CHOICES[name] else default
        elif name in LIMITS:
            low, high = LIMITS[name]
            ok = isinstance(value, (int, float)) and not isinstance(value, bool) and value == value
            value = round(min(max(value, low), high), 1) if ok else default
        elif name == "colors":
            value = value if isinstance(value, list) else []
            value = [item for item in value[:12] if isinstance(item, str) and HEX.fullmatch(item)]
        elif isinstance(default, bool):
            value = value is True
        elif name.endswith(("color", "background")):
            value = value if isinstance(value, str) and HEX.fullmatch(value) else ""
        else:
            value = str(value)[:200] if value is not None else ""
        out[name] = value
    return out


def clean_series_style(style) -> dict:
    """A series' own look: only what differs from how it would be drawn anyway."""
    style = style if isinstance(style, dict) else {}
    out = {}
    if style.get("dash") in DASHES and style["dash"] != "solid":
        out["dash"] = style["dash"]
    if style.get("marker") in MARKERS:
        out["marker"] = style["marker"]
    for name, low, high in (("width", 0.1, 5), ("marker_size", 0.3, 5), ("opacity", 5, 100)):
        value = style.get(name)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value == value:
            out[name] = round(min(max(value, low), high), 2)
    if style.get("fill") is True:
        out["fill"] = True
    return out


def marker(shape: str, x: float, y: float, size: float, color: str) -> str:
    """A point on a line, with a white edge so it stands out."""
    paint = f'fill="{color}" stroke="#fff" stroke-width=".3"'
    d, a, b = size * 1.3, x - size, x + size
    if shape == "square":
        side = size * 2
        return (
            f'<rect x="{a:.2f}" y="{y - size:.2f}" width="{side:.2f}" height="{side:.2f}" {paint}/>'
        )
    if shape == "cross":
        return (
            f'<path d="M{a:.2f},{y - size:.2f}L{b:.2f},{y + size:.2f}M{a:.2f},{y + size:.2f}'
            f'L{b:.2f},{y - size:.2f}" stroke="{color}" stroke-width="{size * 0.5:.2f}"/>'
        )
    if shape == "diamond":
        corners = [(x, y - d), (x + d, y), (x, y + d), (x - d, y)]
    elif shape == "triangle":
        corners = [(x, y - d), (x + d, y + d * 0.8), (x - d, y + d * 0.8)]
    else:
        return f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{size:.2f}" {paint}/>'
    return f'<path d="M{"L".join(f"{px:.2f},{py:.2f}" for px, py in corners)}Z" {paint}/>'


def line_path(points, top, bottom, how: str) -> str:
    """Smoothed, straight or in steps. Straight stretches are written as curves, so that
    dashed years can split them in the same places."""
    if how == "smooth" or len(points) < 2:
        return curve(points, top, bottom)
    path = f"M{points[0][0]:.2f},{points[0][1]:.2f}"
    for (x0, y0), (x, y) in zip(points, points[1:], strict=False):
        if how == "steps":
            path += f"L{(x0 + x) / 2:.2f},{y0:.2f}L{(x0 + x) / 2:.2f},{y:.2f}L{x:.2f},{y:.2f}"
        else:
            path += f"C{x0:.2f},{y0:.2f} {x:.2f},{y:.2f} {x:.2f},{y:.2f}"
    return path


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
    look=None,
    say=None,
) -> str:
    """`series` is [(values, label, colour)] or [(values, label, colour, style)]. Sizes are in mm.
    `show` writes the axis labels, `say` a value.

    `ends` writes the latest value of each line, next to where it ends. `band` is [(low, high)]
    for each point, such as the range of a group: a grey band behind lines, or a whisker beside
    each column. Kind "columns" draws the first series as columns and the others as ticks, and
    "scatter" only the points. `look` holds the designer's chart settings (LOOK); a series'
    style has width, dash, marker, marker_size, fill and opacity.
    """
    look = clean_look(look)
    labels, width, height = labels[:MAX_POINTS], max(width, 10), max(height, 10)
    series = [
        (list(item[0][:MAX_POINTS]), item[1], item[2], clean_series_style((*item, {})[3]))
        for item in series
    ]
    band = [(None, None)] * len(labels) if band is None else list(band[:MAX_POINTS])
    say = say or ends or (lambda value: f"{value:g}")
    stacked = look["stack"] and kind in ("bar", "area", "line")
    if stacked:
        # Each series on top of the ones before; a missing value adds nothing.
        totals, piled = [0.0] * len(labels), []
        for values, label, color, style in series:
            bottoms = list(totals)
            totals = [t + (v or 0) for t, v in zip(totals, values, strict=False)]
            piled.append((list(totals), label, color, style, bottoms))
        numbers = totals + [0]
    else:
        numbers = [v for values, *_ in series for v in values if v is not None]
    numbers += [v for pair in band for v in pair if v is not None]
    if not labels or not numbers:
        return ""
    font = look["text_size"] * 0.3528 if look["text_size"] else FONT
    ink, lines = look["text_color"] or INK, look["grid_color"] or GRID
    least, most = min(numbers), max(numbers)
    if low is None:
        # Start at 0, so that small changes don't look big.
        low = 0
    # A fixed axis still stretches to fit, because a flattened line would mislead.
    wanted = look["ticks"] or min(max(height / 8, 5), 10)
    marks = ticks(min(low, least), max(0 if high is None else high, most), wanted)
    low, high = marks[0], marks[-1]

    names = show(marks)
    legend = legend and look["legend_at"] != "none"
    title = font * 1.6 if look["title"] else 0
    top = title + (font * 2.2 if legend and look["legend_at"] == "top" else font)
    letters = max(width_of(label) for label in labels)
    longest = letters * font
    turned = look["x_angle"]
    left = max(max(width_of(name) for name in names) * font + 2, 0 if turned else longest / 2)
    if look["y_title"]:
        left += font * 1.5
    right = width - (font * 0.5 if turned else max(longest / 2, font * 0.5))
    if legend and look["legend_at"] == "right":
        right = min(right, width - max(width_of(item[1]) for item in series) * font - 7)
    under = font * 2
    if turned:
        under = font + longest * math.sin(math.radians(turned)) + font * 0.4
    if look["x_title"]:
        under += font * 1.5
    if legend and look["legend_at"] == "bottom":
        under += font * 1.7
    bottom = height - under
    latest = [values[-1] for values, *_ in (piled if stacked else series)]
    if ends and kind not in ("bar", "scatter"):
        room = [width_of(ends(value)) for value in latest if value is not None]
        right = min(right, width - max(room, default=0) * font * 1.1 - 3)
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
        f'height="{height:.2f}mm" font-size="{font:.2f}" font-weight="600" fill="{ink}" role="img">'
        if look != LOOK
        else f'<svg class="chart" viewBox="0 0 {width:.2f} {height:.2f}" width="{width:.2f}mm" '
        f'height="{height:.2f}mm" font-size="{FONT}" font-weight="600" fill="{INK}" role="img">'
    ]
    if look["background"]:
        out.append(
            f'<rect x="{left:.2f}" y="{top:.2f}" width="{right - left:.2f}" '
            f'height="{bottom - top:.2f}" fill="{look["background"]}"/>'
        )
    if look["title"]:
        out.append(words(0, font * 1.15, look["title"], size=font * 1.3, weight=700, color=ink))
    if look["y_title"]:
        middle = (top + bottom) / 2
        out.append(
            f'<text transform="translate({font * 0.9:.2f},{middle:.2f}) rotate(-90)" '
            f'text-anchor="middle" font-weight="400">{escape(look["y_title"])}</text>'
        )
    for mark, name in zip(marks, names, strict=True):
        y = level(mark)
        if look["grid"] in ("y", "both"):
            out.append(
                f'<path d="M{left:.2f},{y:.2f}H{right:.2f}" stroke="{lines}" stroke-width=".25"/>'
            )
        out.append(
            f'<text x="{left - 1.5:.2f}" y="{y + font * 0.35:.2f}" text-anchor="end">'
            f"{escape(name)}</text>"
        )
    if look["grid"] in ("x", "both"):
        out += [f'<path d="M{x:.2f},{top:.2f}V{bottom:.2f}" stroke="{lines}" stroke-width=".25"/>'
                for x in places]  # fmt: skip
    # Make the labels smaller if that fits them all in. Otherwise leave some out.
    # As if there were at least 10, so that charts of the same size have the same labels.
    room = (right - left) / max(9, len(labels) - (kind not in ("bar", "columns"))) - 0.8
    if turned:
        small, every = font, max(1, math.ceil(font * 1.2 / max(room, 0.1)))
    else:
        small = min(font, max(SMALLEST, room / letters)) if letters else font
        every = max(1, math.ceil(letters * small / max(room, 0.1) - 0.001))
    shown = list(range(len(labels) - 1, -1, -every))
    if len(shown) > 1:
        shown[-1] = 0  # always show where it starts
    below = bottom + font * 1.5 if look != LOOK else height - FONT * 0.5
    for position in shown:
        if turned:
            out.append(
                f'<text transform="translate({places[position]:.2f},{bottom + font * 1.1:.2f}) '
                f'rotate(-{turned})" font-size="{small:.2f}" text-anchor="end">'
                f"{escape(labels[position])}</text>"
            )
            continue
        out.append(
            f'<text x="{places[position]:.2f}" y="{below:.2f}" '
            f'font-size="{small:.2f}" text-anchor="middle">{escape(labels[position])}</text>'
        )
    if look["x_title"]:
        y = height - (font * 1.9 if legend and look["legend_at"] == "bottom" else font * 0.3)
        out.append(words((left + right) / 2, y, look["x_title"], "middle", font, 400, ink))

    base = level(0) if low < 0 < high else level(low)
    if look["axis_line"]:
        out.append(
            f'<path d="M{left:.2f},{top:.2f}V{bottom:.2f}M{left:.2f},{base:.2f}H{right:.2f}" '
            f'stroke="{ink}" stroke-width=".3" fill="none"/>'
        )
    if kind == "columns":
        out += columns(
            [item[:3] for item in series], band, places, slot, level, base, labels, dashed
        )
        series_drawn = []
    else:
        out += band_path(band, places, level, top, bottom)
        series_drawn = piled if stacked else [(*item, None) for item in series]
    for order, (values, _, color, style, bottoms) in enumerate(series_drawn):
        opacity = style.get("opacity", 100)
        fade = f' opacity="{opacity / 100:g}"' if opacity < 100 else ""
        if kind == "bar":
            share = look["bar_width"] / 100
            bar = slot * share / (1 if stacked else len(series))
            for n, (place, value) in enumerate(zip(places, values, strict=True)):
                if value is None or (stacked and value == bottoms[n]):
                    continue
                x = place - slot * share / 2 + (0 if stacked else bar * order)
                y, start = level(value), level(bottoms[n]) if stacked else base
                out.append(
                    f'<rect x="{x:.2f}" y="{min(y, start):.2f}" width="{bar:.2f}" '
                    f'height="{max(abs(start - y), 0.1):.2f}" fill="{color}"{fade}/>'
                )
                if look["point_labels"]:
                    shown_value = value - bottoms[n] if stacked else value
                    y_text = (
                        (y + start) / 2 + font * 0.35 if stacked else min(y, start) - font * 0.3
                    )
                    shade = ink_on(color) if stacked else ink
                    text = say(shown_value)
                    out.append(words(x + bar / 2, y_text, text, "middle", font * 0.85, 400, shade))
            continue
        thick = style.get("width", 0.9)
        pattern = DASHES.get(style.get("dash", "solid"), "")
        shape = style.get("marker") or ("circle" if kind == "scatter" else "none")
        size = style.get("marker_size", 1.2 if kind == "scatter" else 1)
        fill = (
            (kind == "area" and order == 0 and not stacked)
            or style.get("fill")
            or (stacked and kind == "area")
        )
        for run in runs(values):
            points = [(places[n], level(values[n])) for n in run]
            if len(points) == 1 and shape == "none":
                x, y = points[0]
                out.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r=".8" fill="{color}"/>')
            elif len(points) > 1 and kind != "scatter":
                path = line_path(points, top, bottom, look["curve"])
                if fill:
                    if stacked:
                        under_line = [(places[n], level(bottoms[n])) for n in reversed(run)]
                        back = line_path(under_line, top, bottom, look["curve"])
                        out.append(
                            f'<path d="{path}L{back[1:]}Z" fill="{color}" fill-opacity=".5"{fade}/>'
                        )
                    else:
                        strength = ".5" if order == 0 and kind == "area" else ".3"
                        out.append(
                            f'<path d="{path}L{points[-1][0]:.2f},{base:.2f}H{points[0][0]:.2f}Z" '
                            f'fill="{color}" fill-opacity="{strength}"{fade}/>'
                        )
                # A line into a dashed year is dashed. Draw each stretch from the same curve.
                pieces = path.split("C")
                flags = [labels[n] in dashed for n in run]
                if look["curve"] == "steps":
                    pieces, flags = [path], [False] * len(run)
                for at, piece in stretches(pieces, points, flags):
                    dash = (
                        ' stroke-dasharray="2 1.2"'
                        if at
                        else (f' stroke-dasharray="{pattern}"' if pattern else "")
                    )
                    caps = ' stroke-linecap="round"' if style.get("dash") == "dot" else ""
                    wide = ".9" if thick == 0.9 else f"{thick:g}"
                    out.append(
                        f'<path d="{piece}" fill="none" stroke="{color}" '
                        f'stroke-width="{wide}"{dash}{caps}{fade}/>'
                    )
            if shape != "none":
                out += [marker(shape, x, y, size, color) for x, y in points]
            if look["point_labels"]:
                for n in run:
                    shown_value = values[n] - bottoms[n] if stacked else values[n]
                    y = level(values[n]) - max(size, 1) - font * 0.3
                    out.append(
                        words(places[n], y, say(shown_value), "middle", font * 0.85, 400, ink)
                    )
    if ends and kind == "columns":
        # Beside the last column: the council's value, then the others' in their colours
        x = places[-1] + slot * 0.42
        found = [(level(v), v, n) for n, v in enumerate(latest) if v is not None]
        found.sort()
        spots = apart([y for y, *_ in found], font * 1.25, top, bottom)
        for y, (_, value, order) in zip(spots, found, strict=True):
            weight, shade = (400, MUTED) if order else (700, ink)
            out.append(words(x + 1.2, y + font * 0.35, ends(value), "start", font, weight, shade))
    elif ends and kind not in ("bar", "scatter"):
        marks = [(level(v), v, s[2], n) for n, (v, s) in enumerate(zip(latest, series, strict=True))
                 if v is not None]  # fmt: skip
        out += [dot(right, y, color) for y, _, color, _ in reversed(marks)]
        marks.sort()
        # Keep the numbers apart when the lines end close together.
        spots = apart([y for y, *_ in marks], font * 1.25, top, bottom)
        for y, (_, value, _, order) in zip(spots, marks, strict=True):
            weight, shade = (400, MUTED) if order else (700, ink)
            out.append(
                words(right + 2.4, y + font * 0.35, ends(value), "start", font, weight, shade)
            )
    if legend:
        out += legend_marks(series, look, font, left, right, top, height, title)
    return "".join(out) + "</svg>"


def legend_marks(series, look, font, left, right, top, height, title) -> list[str]:
    """The legend: along the top (as before), along the bottom, or down the right."""
    out, at = [], look["legend_at"]
    x, y = left, title + font * 0.35
    if at == "bottom":
        y = height - font * 1.15
    elif at == "right":
        x, y = right + 3, top
    for _, label, color, style in series:
        dash = DASHES.get(style.get("dash", "solid"), "")
        if dash and at != "top":
            sample = (
                f'<path d="M{x:.2f},{y + 0.5:.2f}h4" stroke="{color}" stroke-width="1" '
                f'stroke-dasharray="{dash}"/>'
            )
        else:
            sample = f'<rect x="{x:.2f}" y="{y:.2f}" width="4" height="1" fill="{color}"/>'
        if at == "top" and look == LOOK:
            out.append(
                f'<rect x="{x:.2f}" y="{FONT * 0.35:.2f}" width="4" height="1" fill="{color}"/>'
                f'<text x="{x + 5:.2f}" y="{FONT * 1.05:.2f}">{escape(label)}</text>'
            )
        else:
            out.append(
                f'{sample}<text x="{x + 5:.2f}" y="{y + font * 0.7:.2f}">{escape(label)}</text>'
            )
        if at == "right":
            y += font * 1.5
        else:
            x += 9 + width_of(label) * font
    return out


def pie_svg(labels, values, colors, width, height, donut=False, say=None, look=None) -> str:
    """A share of the whole for each row, as slices, with a legend beside it. `colors` are used
    in turn for the slices drawn."""
    look = clean_look(look)
    font = look["text_size"] * 0.3528 if look["text_size"] else FONT
    ink = look["text_color"] or INK
    drawn = [(label, value) for label, value in zip(labels, values, strict=False)
             if value is not None and value > 0][:60]  # fmt: skip
    colors = list(colors) or list(PALETTE)
    parts = [(label, value, colors[n % len(colors)]) for n, (label, value) in enumerate(drawn)]
    total = sum(value for _, value, _ in parts)
    if not parts or not total:
        return ""
    say = say or (lambda value: f"{value:g}")
    title = font * 1.6 if look["title"] else 0
    key = max(width_of(label) for label, _, _ in parts) * font + font * 6
    show_key = look["legend_at"] != "none"
    size = min(height - title, width - (key if show_key else 0)) - 1
    if size < 5:
        size, show_key = min(width, height - title) - 1, False
    r = size / 2
    cx, cy = r + 0.5, title + r + 0.5
    out = (
        [words(0, font * 1.15, look["title"], size=font * 1.3, weight=700, color=ink)]
        if look["title"]
        else []
    )
    angle = -math.pi / 2
    for _, value, color in parts:
        turn = value / total * math.tau
        if turn >= math.tau - 1e-9:
            out.append(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.2f}" fill="{color}"/>')
        else:
            x0, y0 = cx + r * math.cos(angle), cy + r * math.sin(angle)
            x1, y1 = cx + r * math.cos(angle + turn), cy + r * math.sin(angle + turn)
            big = 1 if turn > math.pi else 0
            out.append(
                f'<path d="M{cx:.2f},{cy:.2f}L{x0:.2f},{y0:.2f}A{r:.2f},{r:.2f} 0 {big} 1 '
                f'{x1:.2f},{y1:.2f}Z" fill="{color}" stroke="#fff" stroke-width=".3"/>'
            )
        if look["point_labels"] and turn > 0.3:
            middle = angle + turn / 2
            spot = r * (0.78 if donut else 0.62)
            x, y = cx + spot * math.cos(middle), cy + spot * math.sin(middle) + font * 0.35
            share = f"{value / total:.0%}"
            out.append(words(x, y, share, "middle", font * 0.85, 700, ink_on(color)))
        angle += turn
    if donut:
        out.append(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r * 0.55:.2f}" fill="#fff"/>')
        out.append(words(cx, cy + font * 0.4, say(total), "middle", font * 1.1, 700, ink))
    if show_key:
        room = max(1, int((height - title) // (font * 1.45)))
        listed = parts if len(parts) <= room else parts[: room - 1]
        x, y = size + 3, title + max(font, (size - len(listed) * font * 1.45) / 2)
        if len(listed) < len(parts):
            more = len(parts) - len(listed)
            out.append(words(x + font * 1.4, y + len(listed) * font * 1.45, f"and {more} more",
                             size=font, weight=400, color=MUTED))  # fmt: skip
        for label, value, color in listed:
            out.append(
                f'<rect x="{x:.2f}" y="{y - font * 0.75:.2f}" width="{font * 0.9:.2f}" '
                f'height="{font * 0.9:.2f}" rx=".3" fill="{color}"/>'
            )
            out.append(
                words(
                    x + font * 1.4,
                    y,
                    f"{label}  {value / total:.0%}",
                    size=font,
                    weight=400,
                    color=ink,
                )
            )
            y += font * 1.45
    return canvas(width, height, out, "chart pie")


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
