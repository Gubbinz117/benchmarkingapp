"""Each person's look for the site (user's request, 2026-12-31): a style, colours and fonts.

No Django. `clean` keeps only known choices; `css` writes the variables for the page's own
<style>, built on the server so a page never shows the standard look first. With every choice
at its default, `css` gives nothing and the site looks exactly as before.

Colours come from one accent colour, worked out in OKLCH so every hue gets the same lightness
steps. Text on a colour always gets 4.5:1 contrast (WCAG AA): a light accent is darkened for
links and buttons rather than left unreadable. Status colours (good, warning, problem) and the
charts' colours never change: they mean something.
"""

import math
import re

# The ten styles people meet most on the web (design write-ups 2024-26, and the design systems
# behind most sites). Each is shapes and feel in themes.css (`body.style-<key>`), plus the
# font, background and sidebar it starts with here.
STYLES = {
    "fluent": {
        "label": "Fluent",
        "about": "Soft shadows and gentle corners, as in Microsoft's apps. The standard look.",
        "font": "segoe", "heading": "same", "background": "tint", "sidebar": "dark",
    },
    "material": {
        "label": "Material",
        "about": "Rounded cards, pill buttons and tinted surfaces, as in Google's apps.",
        "font": "neo_grotesque", "heading": "same", "background": "tint", "sidebar": "light",
    },
    "minimal": {
        "label": "Minimal",
        "about": "White space, thin lines and no shadows. Content first.",
        "font": "system", "heading": "same", "background": "neutral", "sidebar": "light",
    },
    "flat": {
        "label": "Flat",
        "about": "Solid blocks of colour, no shadows or borders, bold headings.",
        "font": "humanist", "heading": "same", "background": "tint", "sidebar": "accent",
    },
    "glass": {
        "label": "Glass",
        "about": "Frosted, see-through cards over a soft wash of colour (glassmorphism).",
        "font": "system", "heading": "same", "background": "tint", "sidebar": "dark",
    },
    "soft": {
        "label": "Soft",
        "about": "Raised and pressed shapes from light and shadow (neumorphism).",
        "font": "rounded", "heading": "same", "background": "neutral", "sidebar": "light",
    },
    "brutalist": {
        "label": "Neo-brutalist",
        "about": "Thick outlines, hard shadows and square corners. Loud on purpose.",
        "font": "neo_grotesque", "heading": "industrial", "background": "warm", "sidebar": "light",
    },
    "corporate": {
        "label": "Corporate",
        "about": "Square, ordered and quiet: thin rules, small capitals over tables.",
        "font": "neo_grotesque", "heading": "same", "background": "cool", "sidebar": "dark",
    },
    "editorial": {
        "label": "Editorial",
        "about": "Like a newspaper or magazine: serif headings, rules and paper tones.",
        "font": "humanist", "heading": "transitional", "background": "paper", "sidebar": "light",
    },
    "retro": {
        "label": "Retro",
        "about": "Warm colours, chunky outlines and typewriter headings.",
        "font": "rounded", "heading": "slab", "background": "warm", "sidebar": "accent",
    },
}  # fmt: skip

# Font stacks from Modern Font Stacks (modernfontstacks.com, CC0): fonts already on Windows,
# Mac, Linux and phones, so nothing is downloaded and nothing is asked of another site.
FONTS = {
    "segoe": ("Standard (Segoe UI)", '"Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif'),
    "system": ("Your device's own", "system-ui, sans-serif"),
    "neo_grotesque": ("Neo-grotesque (Inter, Roboto, Helvetica)",
                      'Inter, Roboto, "Helvetica Neue", "Arial Nova", "Nimbus Sans", Arial, '
                      "sans-serif"),
    "humanist": ("Humanist (Calibri, Gill Sans, Ubuntu)",
                 'Seravek, "Gill Sans Nova", Ubuntu, Calibri, "DejaVu Sans", source-sans-pro, '
                 "sans-serif"),
    "geometric": ("Geometric (Avenir, Montserrat, Corbel)",
                  'Avenir, Montserrat, Corbel, "URW Gothic", source-sans-pro, sans-serif'),
    "rounded": ("Rounded (Quicksand, Arial Rounded)",
                'ui-rounded, "Hiragino Maru Gothic ProN", Quicksand, Comfortaa, Manjari, '
                '"Arial Rounded MT", "Arial Rounded MT Bold", Calibri, source-sans-pro, '
                "sans-serif"),
    "industrial": ("Industrial (Bahnschrift, DIN, Franklin Gothic)",
                   'Bahnschrift, "DIN Alternate", "Franklin Gothic Medium", "Nimbus Sans Narrow", '
                   "sans-serif-condensed, sans-serif"),
    "transitional": ("Serif (Charter, Cambria)",
                     'Charter, "Bitstream Charter", "Sitka Text", Cambria, serif'),
    "old_style": ("Old style serif (Palatino, Iowan)",
                  '"Iowan Old Style", "Palatino Linotype", "URW Palladio L", P052, serif'),
    "didone": ("Elegant serif (Didot, Bodoni)",
               'Didot, "Bodoni MT", "Noto Serif Display", "URW Palladio L", P052, Sylfaen, serif'),
    "slab": ("Slab serif (Rockwell)",
             'Rockwell, "Rockwell Nova", "Roboto Slab", "DejaVu Serif", "Sitka Small", serif'),
    "mono": ("Monospace (Cascadia, Consolas)",
             'ui-monospace, "Cascadia Code", "Source Code Pro", Menlo, Consolas, '
             '"DejaVu Sans Mono", monospace'),
}  # fmt: skip

# Accents to pick from; any other colour can be chosen too. Each passes 4.5:1 with white text.
ACCENTS = {
    "#5d2381": "Purple (standard)",
    "#3b3fb6": "Indigo",
    "#0f6cbd": "Blue",
    "#03787c": "Teal",
    "#107c41": "Green",
    "#5c6b00": "Olive",
    "#b34700": "Orange",
    "#c50f1f": "Red",
    "#b4009e": "Magenta",
    "#475569": "Slate",
}
STANDARD_ACCENT = "#5d2381"
MODES = {"auto": "Same as my device", "light": "Light", "dark": "Dark"}
BACKGROUNDS = {
    "style": "The style's own",
    "tint": "Tinted with the accent",
    "neutral": "Neutral grey",
    "warm": "Warm",
    "cool": "Cool",
    "paper": "Paper",
}
SIDEBARS = {"style": "The style's own", "dark": "Dark", "light": "Light", "accent": "Accent colour"}
SIZES = {"small": ("Small", "93.75%"), "standard": ("Standard", ""), "large": ("Large", "112.5%"),
         "larger": ("Larger", "125%")}  # fmt: skip
CORNERS = {"style": "The style's own", "square": "Square", "slight": "Slightly rounded",
           "round": "Rounded", "pill": "Very rounded"}  # fmt: skip

DEFAULT = {
    "style": "fluent", "mode": "auto", "accent": STANDARD_ACCENT, "background": "style",
    "sidebar": "style", "font": "style", "heading": "style", "size": "standard", "corners": "style",
}  # fmt: skip
HEX = re.compile(r"#[0-9a-f]{6}")


def clean(raw) -> dict:
    """Only known choices, each falling back to its default."""
    raw = raw if isinstance(raw, dict) else {}
    allowed = {
        "style": STYLES, "mode": MODES, "background": BACKGROUNDS, "sidebar": SIDEBARS,
        "font": {"style": 1, **FONTS}, "heading": {"style": 1, "same": 1, **FONTS},
        "size": SIZES, "corners": CORNERS,
    }  # fmt: skip
    theme = {
        key: raw.get(key) if raw.get(key) in choices else DEFAULT[key]
        for key, choices in allowed.items()
    }
    accent = str(raw.get("accent", "")).strip().lower()
    theme["accent"] = accent if HEX.fullmatch(accent) else STANDARD_ACCENT
    return {key: theme[key] for key in DEFAULT}


def chosen(theme: dict) -> dict:
    """What actually applies: "the style's own" replaced by the style's choice."""
    theme = clean(theme)
    style = STYLES[theme["style"]]
    for key in ("background", "sidebar", "font", "heading"):
        if theme[key] == "style":
            theme[key] = style[key]
    if theme["heading"] == "same":
        theme["heading"] = theme["font"]
    return theme


def body_class(theme) -> str:
    theme = chosen(theme)
    parts = [] if theme["style"] == "fluent" else [f"style-{theme['style']}"]
    if theme["sidebar"] != "dark":
        parts.append(f"side-{theme['sidebar']}")
    if theme["corners"] != "style":
        parts.append(f"corners-{theme['corners']}")
    return " ".join(parts)


def css(theme) -> str:
    """The variables for this person's look, or "" for the standard look."""
    theme = chosen(theme)
    lines = []
    if theme["size"] != "standard":
        lines.append(f"html {{ font-size: {SIZES[theme['size']][1]}; }}")
    fonts = []
    if theme["font"] != "segoe":
        fonts.append(f"--font: {FONTS[theme['font']][1]};")
    if theme["heading"] != theme["font"]:
        fonts.append(f"--font-head: {FONTS[theme['heading']][1]};")
    if fonts:
        lines.append(":root { " + " ".join(fonts) + " }")
    custom = theme["accent"] != STANDARD_ACCENT or theme["background"] != "tint"
    if custom:
        light = palette(theme["accent"], theme["background"], False)
        dark = palette(theme["accent"], theme["background"], True)
    else:
        light, dark = STANDARD_LIGHT, STANDARD_DARK
    if theme["mode"] == "light":
        lines.append(":root { color-scheme: light; " + variables(light) + " }")
    elif theme["mode"] == "dark":
        lines.append(":root { color-scheme: dark; " + variables(dark) + " }")
    elif custom:
        lines.append(":root { " + variables(light) + " }")
        lines.append("@media (prefers-color-scheme: dark) { :root { " + variables(dark) + " } }")
    return "\n".join(lines)


def variables(values: dict) -> str:
    return " ".join(f"--{name}: {value};" for name, value in values.items())


# The standard purple, as in app.css, for choosing light or dark on purpose.
STANDARD_LIGHT = {
    "bg-page": "#e6dfee", "bg-card": "#f7f4fa", "bg-nav": "#efe9f4", "bg-head": "#d9cde5",
    "bg-hover": "#e4daed", "bg-selected": "#d9cde5", "fg": "#21152b", "fg-2": "#3f3150",
    "fg-3": "#5c4d6b", "line": "#d6cbe0", "band": "#e4e1e8", "line-control": "#b9a9c8",
    "line-strong": "#6d5a7f", "brand": "#5d2381", "brand-hover": "#4a1a69",
    "brand-pressed": "#371250", "link": "#5d2381", "brand-bg": "#e8d9f3", "brand-fg": "#4a1a69",
    "brand-line": "#c3a3da", "ok-bg": "#d9efdb", "ok-fg": "#0b5c13", "ok-line": "#8cc792",
    "warn-bg": "#fbe6cf", "warn-fg": "#7c3206", "warn-line": "#e6b27c", "bad-bg": "#f9dcdf",
    "bad-fg": "#9a0d1a", "bad-line": "#e29aa2", "side": "#2b1339", "side-fg": "#ddcfe8",
    "side-hover": "#41224f", "side-on": "#5d2381", "side-mark": "#d3a5f0",
    "shadow": "0 1px 2px #2b133926, 0 2px 6px #2b13391a",
}  # fmt: skip
STANDARD_DARK = {
    **STANDARD_LIGHT,
    "bg-page": "#18101f", "bg-card": "#251b2e", "bg-nav": "#1f1627", "bg-head": "#37284a",
    "bg-hover": "#382a46", "bg-selected": "#40304f", "fg": "#f5effa", "fg-2": "#d8cbe3",
    "fg-3": "#b3a2c2", "line": "#3d2e4b", "band": "#3a3044", "line-control": "#66537a",
    "line-strong": "#a692b8", "brand": "#7b3ba6", "brand-hover": "#8d4bb9",
    "brand-pressed": "#5d2381", "link": "#d0a6ee", "brand-bg": "#3d2153", "brand-fg": "#e0c2f5",
    "brand-line": "#67398a", "ok-bg": "#123619", "ok-fg": "#9fd8a5", "ok-line": "#2c7336",
    "warn-bg": "#47280c", "warn-fg": "#f5b880", "warn-line": "#875017", "bad-bg": "#471219",
    "bad-fg": "#f3b3ba", "bad-line": "#8f2530", "side": "#100916", "shadow": "0 1px 3px #0006",
}  # fmt: skip
STATUS = {key: STANDARD_LIGHT[key] for key in STANDARD_LIGHT if key[:3] in ("ok-", "war", "bad")}
STATUS_DARK = {key: STANDARD_DARK[key] for key in STATUS}

# Backgrounds: the hue and colourfulness of the surfaces (None: the accent's own hue).
SURFACES = {"tint": (None, 0.03), "neutral": (0, 0.0), "warm": (75, 0.025), "cool": (240, 0.02),
            "paper": (85, 0.035)}  # fmt: skip


def palette(accent: str, background: str, dark: bool) -> dict:
    """Every colour variable app.css uses, from one accent, for light or dark."""
    lightness, chroma, hue = oklch(accent)
    surface_hue, surface_chroma = SURFACES[background]
    s_hue = hue if surface_hue is None else surface_hue
    s_chroma = min(surface_chroma, chroma * 0.3) if surface_hue is None else surface_chroma

    def surface(level, more=1.0):
        return hex_of(level, s_chroma * more, s_hue)

    def ink(level, amount=0.35):
        return hex_of(level, min(chroma * amount, 0.06), hue)

    if dark:
        card = surface(0.235, 1.2)
        values = {
            "bg-page": surface(0.18, 1.2), "bg-card": card, "bg-nav": surface(0.205, 1.2),
            "bg-head": surface(0.3, 1.4), "bg-hover": surface(0.305, 1.4),
            "bg-selected": surface(0.33, 1.5), "fg": ink(0.96, 0.1), "fg-2": ink(0.86, 0.2),
            "fg-3": ink(0.76, 0.25), "line": surface(0.32, 1.3), "band": surface(0.31, 0.8),
            "line-control": surface(0.46, 1.6), "line-strong": surface(0.7, 1.4),
        }  # fmt: skip
        brand = button_colour(lightness, chroma, hue, low=0.42, high=0.58)
        b_light, _, _ = oklch(brand)
        values |= {
            "brand": brand, "brand-hover": hex_of(b_light + 0.06, chroma, hue),
            "brand-pressed": hex_of(b_light - 0.06, chroma, hue),
            "link": readable(hex_of(0.8, min(chroma, 0.14), hue), card, lighter=True),
            "brand-bg": hex_of(0.31, min(chroma, 0.09), hue),
            "brand-fg": hex_of(0.88, min(chroma, 0.08), hue),
            "brand-line": hex_of(0.45, min(chroma, 0.12), hue),
            "side": hex_of(0.13, min(chroma, 0.04), hue),
            "side-fg": hex_of(0.88, min(chroma, 0.04), hue),
            "side-hover": hex_of(0.26, min(chroma, 0.06), hue), "side-on": brand,
            "side-mark": hex_of(0.82, min(chroma, 0.12), hue), "shadow": "0 1px 3px #0006",
        }  # fmt: skip
        values |= STATUS_DARK
    else:
        card = surface(0.975, 0.5)
        values = {
            "bg-page": surface(0.92), "bg-card": card, "bg-nav": surface(0.95, 0.8),
            "bg-head": surface(0.875, 1.4), "bg-hover": surface(0.91, 1.3),
            "bg-selected": surface(0.875, 1.4), "fg": ink(0.2), "fg-2": ink(0.33),
            "fg-3": ink(0.45, 0.3), "line": surface(0.86, 1.2), "band": surface(0.9, 0.6),
            "line-control": surface(0.74, 1.6), "line-strong": surface(0.5, 1.6),
        }  # fmt: skip
        brand = button_colour(lightness, chroma, hue, low=0.25, high=0.6)
        b_light, _, _ = oklch(brand)
        values |= {
            "brand": brand, "brand-hover": hex_of(b_light - 0.06, chroma, hue),
            "brand-pressed": hex_of(b_light - 0.12, chroma, hue),
            "link": readable(brand, card, lighter=False),
            "brand-bg": hex_of(0.92, min(chroma, 0.05), hue),
            "brand-fg": readable(
                hex_of(0.4, chroma, hue), hex_of(0.92, min(chroma, 0.05), hue), lighter=False
            ),
            "brand-line": hex_of(0.78, min(chroma, 0.09), hue),
            "side": hex_of(0.22, min(chroma, 0.07), hue),
            "side-fg": hex_of(0.88, min(chroma, 0.04), hue),
            "side-hover": hex_of(0.31, min(chroma, 0.08), hue), "side-on": brand,
            "side-mark": hex_of(0.8, min(chroma, 0.12), hue),
            "shadow": f"0 1px 2px {hex_of(0.2, 0.05, hue)}26, 0 2px 6px {hex_of(0.2, 0.05, hue)}1a",
        }  # fmt: skip
        values |= STATUS
    values["on-brand"] = "#ffffff" if contrast(values["brand"], "#ffffff") >= 4.5 else "#111111"
    values["hero"] = values["brand"] if not dark else hex_of(0.36, chroma, hue)
    values["hero-soft"] = "#ffffffd9" if values["on-brand"] == "#ffffff" else "#111111d9"
    return values


def button_colour(lightness, chroma, hue, low, high) -> str:
    """The accent itself where white text reads on it; otherwise the nearest that does."""
    level = min(max(lightness, low), high)
    colour = hex_of(level, chroma, hue)
    while contrast(colour, "#ffffff") < 4.5 and level > 0.05:
        level -= 0.01
        colour = hex_of(level, chroma, hue)
    return colour


def readable(colour: str, background: str, lighter: bool) -> str:
    """The colour, made lighter or darker until it reads on the background at 4.5:1."""
    level, chroma, hue = oklch(colour)
    while contrast(colour, background) < 4.5 and 0.02 < level < 0.98:
        level += 0.01 if lighter else -0.01
        colour = hex_of(level, chroma, hue)
    return colour


# sRGB and OKLCH (Björn Ottosson's OKLab), enough for picking steps of one hue.
def _linear(channel: float) -> float:
    return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4


def _gamma(channel: float) -> float:
    channel = min(max(channel, 0.0), 1.0)
    return 12.92 * channel if channel <= 0.0031308 else 1.055 * channel ** (1 / 2.4) - 0.055


def oklch(colour: str) -> tuple[float, float, float]:
    r, g, b = (_linear(int(colour[i : i + 2], 16) / 255) for i in (1, 3, 5))
    l_ = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m_ = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s_ = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    lightness = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b2 = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    return lightness, math.hypot(a, b2), math.degrees(math.atan2(b2, a)) % 360


def _rgb(lightness: float, chroma: float, hue: float) -> tuple[float, float, float]:
    a, b = chroma * math.cos(math.radians(hue)), chroma * math.sin(math.radians(hue))
    l_ = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m_ = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s_ = (lightness - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return (
        4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_,
        -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_,
        -0.0041960863 * l_ - 0.7034186147 * m_ + 1.7076147010 * s_,
    )


def hex_of(lightness: float, chroma: float, hue: float) -> str:
    """The colour, with its colourfulness reduced until it fits in sRGB (hue and lightness kept)."""
    lightness = min(max(lightness, 0.0), 1.0)
    for _ in range(30):
        rgb = _rgb(lightness, chroma, hue)
        if all(-0.0005 <= channel <= 1.0005 for channel in rgb):
            break
        chroma *= 0.9
    return "#" + "".join(f"{round(_gamma(channel) * 255):02x}" for channel in rgb)


def luminance(colour: str) -> float:
    r, g, b = (_linear(int(colour[i : i + 2], 16) / 255) for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(one: str, two: str) -> float:
    high, low = sorted((luminance(one[:7]), luminance(two[:7])), reverse=True)
    return (high + 0.05) / (low + 0.05)
