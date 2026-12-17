"""Pictures that come with the app, as SVG so they stay sharp in a PDF.

The map, the Stirling Council logo and the icons are from https://github.com/SC-TPP/LGBF
(see silver/starting/LICENSE-LGBF.txt).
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
