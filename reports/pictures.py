"""Pictures that come with the app, as SVG so they stay sharp in a PDF.

The map, the Stirling Council logo and the icons are from https://github.com/SC-TPP/LGBF
(see silver/starting/LICENSE-LGBF.txt). The theme icons are drawn for this app.
"""

import re
from html import escape
from pathlib import Path

NAMES = {
    "scotland": "Map of Scotland",
    "councils": "Map of councils, with yours picked out",
    "stirling": "Stirling Council logo",
}
COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}")
# Read when this is imported, because the sandbox can't open the app's files later.
FILES = {
    name: (Path(__file__).parent / "pictures" / f"{name}.svg").read_text(encoding="utf-8")
    for name in ("councils", "stirling")
}
SMALL_WORDS = {"and", "city", "council", "islands", "of", "the"}
OTHER_NAMES = {"eilean siar": "na h eileanan an iar", "western isles": "na h eileanan an iar"}

UP = "M14.15 30.75 12 28.6l12-12 12 11.95-2.15 2.15L24 20.85Z"
DOWN = "m24 30.75-12-12 2.15-2.15L24 26.5l9.85-9.85L36 18.8Z"
LEVEL = "M8 25.5v-3h32v3Z"
RIBBON = (
    "M31 34.391C36.328 31.794 39.999 26.326 39.999 20c0-8.837-7.163-16-16-16s-16 7.163-16 16"
    "c0 6.327 3.672 11.796 9.001 14.392V43c0 .369.203.708.528.882.325.174.72.155 1.027-.05L24 "
    "40.202l5.445 3.63c.307.205.702.224 1.027.05.325-.174.528-.513.528-.882ZM24 34c7.731 0 "
    "14-6.268 14-14S31.731 6 24 6 10 12.268 10 20s6.267 14 14 14Z"
)


def colour(value, otherwise: str) -> str:
    return value if isinstance(value, str) and COLOUR.fullmatch(value) else otherwise


def plain_name(name: str) -> str:
    """Councils are written in different ways: City of Edinburgh, Edinburgh City."""
    words = re.findall(r"[a-z]+", name.lower())
    short = " ".join(word for word in words if word not in SMALL_WORDS)
    return OTHER_NAMES.get(short, short)


def picture_svg(name: str, color: str = "", highlight: str = "", highlight_color: str = "") -> str:
    """One of NAMES, or nothing."""
    if name == "stirling":
        svg = FILES[name]
        return re.sub(r'fill="#\w+"', f'fill="{color}"', svg) if colour(color, "") else svg
    if name not in NAMES:
        return ""
    fill = colour(color, "#9b9b9b" if name == "scotland" else "#dedede")
    # The same colour around each council hides the hairline gaps between them.
    svg = FILES["councils"].replace(
        "<svg ", f'<svg fill="{fill}" stroke="{fill}" stroke-linejoin="round" ', 1
    )
    if name == "scotland":
        return svg
    wanted = {plain_name(part) for part in str(highlight).split(";") if part.strip()}
    mark = colour(highlight_color, "#5d2381")

    def paint(match):
        if plain_name(match[1]) not in wanted:
            return match[0]
        return f'<path fill="{mark}" stroke="{mark}" data-name="{match[1]}"'

    return re.sub(r'<path data-name="([^"]+)"', paint, svg)


# Line icons on a 24 by 24 grid, one for each group of indicators
THEMES = {
    "Opening": '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.6v.4"/>',
    "Education": (
        '<path d="M2 9.5 12 4.5l10 5-10 5z"/>'
        '<path d="M6 11.6V16c0 1.6 2.7 3 6 3s6-1.4 6-3v-4.4M22 9.5v6"/>'
    ),
    "Care": (
        '<path d="M12 20s-7.5-4.6-7.5-10.2A4.1 4.1 0 0 1 12 7.4a4.1 4.1 0 0 1 7.5 2.4'
        'C19.5 15.4 12 20 12 20z"/>'
    ),
    "Environment": (
        '<path d="M5.5 19.5C4 11 9 4.5 20 4.5c0 10.5-5.5 15.5-14 15"/><path d="M5.5 19.5 13 12"/>'
    ),
    "Economy": (
        '<path d="M3.5 20.5h17M7 17v-3.5M12 17v-6M17 17V9"/>'
        '<path d="m4.5 10 5-4.5 3 2.5 6.5-5M15.5 3h3.5v3.5"/>'
    ),
    "Property & Regulation": (
        '<path d="M4.5 20.5V5.5l8-3v18M12.5 9.5h7v11M3 20.5h18M8 8h1.5M8 12h1.5M8 16h1.5'
        'M15.5 13h1.5M15.5 17h1.5"/>'
    ),
    "Corporate": (
        '<path d="M3 9 12 4l9 5H3zM5.5 9v8.5M10 9v8.5M14 9v8.5M18.5 9v8.5M3 20.5h18M4 17.5h16"/>'
    ),
}


def theme_icon_svg(name: str, color: str = "", width: float = 1.7, standalone=False) -> str:
    """The icon for a group of indicators, or "" if there isn't one."""
    if name not in THEMES:
        return ""
    width = min(max(width, 0.5), 4)
    start = 'xmlns="http://www.w3.org/2000/svg"' if standalone else 'class="icon"'
    return (
        f'<svg {start} viewBox="0 0 24 24" fill="none" stroke="{colour(color, "currentColor")}" '
        f'stroke-width="{width:g}" stroke-linecap="round" stroke-linejoin="round">'
        f"{THEMES[name]}</svg>"
    )


def icon_svg(path: str, color: str, name: str = "arrow") -> str:
    return f'<svg class="{name}" viewBox="6 12 36 24" fill="{color}"><path d="{path}"/></svg>'


def trend_svg(change: float, better: float | None) -> str:
    """An arrow for the direction, coloured by whether that's good."""
    color = "#7a7a7a" if not better else "#2f8f2f" if better > 0 else "#e02020"
    return icon_svg(LEVEL if not change else UP if change > 0 else DOWN, color)


def badge_svg(text: str, color: str = "") -> str:
    """A ribbon with a rank on it."""
    size = 11 if len(text) < 4 else 9
    return (
        f'<svg class="badge" viewBox="7 3 34 42" fill="{colour(color, "#2f5b8f")}">'
        f'<circle cx="24" cy="20" r="11.6"/><path fill-rule="evenodd" d="{RIBBON}"/>'
        f'<text x="24" y="{20 + size * 0.36:.2f}" font-size="{size}" font-weight="700" '
        f'text-anchor="middle" fill="#fff">{escape(text)}</text></svg>'
    )


SHADES = ["#efe6f5", "#d6bfe8", "#b48fd4", "#8a5bb4", "#5d2381"]  # lowest to highest
NO_FIGURE = "#ffffff"


def shaded_map(figures: dict[str, float], show, own: str = "") -> tuple[str, list]:
    """Councils shaded by a figure (user's pick: maps), in five bands of about as many councils
    each, lightest the lowest: it says nothing about better or worse. Councils with no figure
    are left white. Returns the SVG and the bands, [(colour, label)]."""
    named = {plain_name(name): value for name, value in figures.items() if value is not None}
    values = sorted(named.values())
    count = min(len(SHADES), len(set(values)))
    # Nearly equal numbers of councils in each band; equal figures always share a band.
    groups: list[list[float]] = []
    for n, value in enumerate(values):
        band = min(count - 1, n * count // len(values))
        if groups and (value == groups[-1][-1] or band < len(groups)):
            groups[-1].append(value)
        else:
            groups.append([value])
    shades = SHADES[len(SHADES) - len(groups) :] if groups else []
    starts = [group[0] for group in groups]
    bands = [
        (shade, show(g[0]) if g[0] == g[-1] else f"{show(g[0])} to {show(g[-1])}")
        for shade, g in zip(shades, groups, strict=True)
    ]
    mine = plain_name(own) if own else ""

    def shade(value):
        return shades[sum(value >= start for start in starts) - 1] if shades else NO_FIGURE

    def paint(match):
        name, rest = match[1], match[2]
        value = named.get(plain_name(name))
        fill = NO_FIGURE if value is None else shade(value)
        tip = f"{name}: {'no figure' if value is None else show(value)}"
        edge = ' stroke="#21152b" stroke-width="2.5"' if plain_name(name) == mine else ""
        return (
            f'<path fill="{fill}" data-name="{escape(name)}"{edge}{rest}>'
            f"<title>{escape(tip)}</title></path>"
        )

    svg = re.sub(r'<path data-name="([^"]+)"([^>]*?)/>', paint, FILES["councils"])
    svg = svg.replace(
        "<svg ", '<svg stroke="#8b7f96" stroke-width="0.6" stroke-linejoin="round" role="img" ', 1
    )
    # The council itself last, so its outline is drawn on top of its neighbours'.
    found = re.search(r'<path [^>]*stroke-width="2.5".*?</path>', svg)
    if found:
        svg = svg.replace(found[0], "", 1).replace("</svg>", found[0] + "</svg>", 1)
    return svg, bands
