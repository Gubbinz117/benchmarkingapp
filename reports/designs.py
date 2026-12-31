"""Turn a visual design into a Jinja2 template and CSS that people can read and edit.

A design's body is {"elements": [...], "repeat": {...}, "sample": {...}, "plain": bool}.
`repeat` (pages) makes one page for each value of a column, `sample` (snippets) is the data
shown while designing, and `plain` leaves out what appears on every page. Pages also have a
`title`, if it isn't their name, and a `heading` to go under in the contents.
"""

import json
import keyword
import re

from .charts import LOOK, clean_look, clean_series_style
from .pictures import NAMES as PICTURES
from .pictures import THEMES

TYPES = ("text", "image", "chart", "table", "trend", "badge", "snippet", "contents", "list", "html")
MAX_ELEMENTS, MAX_TEXT = 200, 50_000
COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}")
TOKEN = re.compile(r"(\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\})", re.S)
WHOLE = re.compile(r"\s*\{\{((?:(?!\}\}).)*)\}\}\s*", re.S)
STYLE = {
    "size": (0, 200, 11),
    "padding": (0, 100, 0),
    "border_width": (0, 20, 0),
    "radius": (0, 500, 0),
}
WEIGHTS = (300, 400, 600, 700)
ALIGN, VERTICAL = ("left", "center", "right"), ("top", "middle", "bottom")
TEXT_ALIGN = (*ALIGN, "justify")
# Fonts Chrome has when it makes the PDF: Open Sans comes with every report, DejaVu with the image.
FONTS = {
    "sans": '"DejaVu Sans", Verdana, sans-serif',
    "serif": '"DejaVu Serif", Georgia, serif',
    "mono": '"DejaVu Sans Mono", Consolas, monospace',
}
# Settings that write CSS only when they aren't the default, so older designs look the same.
MORE_STYLE = {
    "letter": (-5, 20, 0),  # letter spacing, pt
    "line": (0, 4, 0),  # line height, 0 for the usual
    "text_columns": (1, 6, 1),
    "column_gap": (0, 50, 5),
    "opacity": (0, 100, 100),
    "rotate": (-360, 360, 0),
    "shadow_x": (-20, 20, 0.2),
    "shadow_y": (-20, 20, 0.5),
    "shadow_blur": (0, 20, 0),
    "angle": (0, 360, 180),
}
CHOICES = {
    "font": ("", *FONTS),
    "decoration": ("", "underline", "line-through", "overline"),
    "transform": ("", "uppercase", "lowercase", "capitalize"),
    "wrap": ("", "nowrap", "ellipsis"),
    "border_style": ("solid", "dashed", "dotted", "double"),
    "overflow": ("", "visible"),
}
SIDES = "trbl"
# Tests in conditions and filters. "is" and "is not" take several values separated by ;.
OPS = ("is", "is not", ">", ">=", "<", "<=", "contains", "starts", "blank", "filled")
MARKERS = ("lines", "bullets", "numbers", "commas")
INLINE = {"b", "strong", "i", "em", "u", "s", "sub", "sup", "br", "span", "a", "ul", "ol", "li"}
LINK = re.compile(r"(https?://|mailto:)[^\s\"'<>]+")
INLINE_STYLE = ("color", "background-color", "font-size", "font-weight", "font-style")
INLINE_STYLE += ("text-decoration", "text-decoration-line")
TAG = re.compile(r"<(/?)([a-zA-Z][a-zA-Z0-9]*)([^<>]*)>")
STYLE_VALUE = re.compile(r"#[0-9a-fA-F]{3,8}|rgba?\([\d\s.,%]+\)|[\w .%-]{1,40}")


class DesignError(ValueError):
    """The browser sent something that isn't a design."""


def number(value, low: float, high: float, default: float = 0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    if value != value:
        return default
    return round(min(max(value, low), high), 2)


def text(value, limit: int = 500) -> str:
    return value.replace("\r\n", "\n")[:limit] if isinstance(value, str) else ""


def colour(value) -> str:
    return value if isinstance(value, str) and COLOUR.fullmatch(value) else ""


def items(value, limit: int) -> list[dict]:
    value = value if isinstance(value, list) else []
    return [item for item in value[:limit] if isinstance(item, dict)]


def choice(value, options, default=None):
    return value if value in options else (options[0] if default is None else default)


def clean_condition(value) -> dict | None:
    """{"all": bool, "tests": [{"left", "op", "right"}]}: when to show something or change it."""
    if not isinstance(value, dict):
        return None
    tests = [
        {
            "left": text(item.get("left")),
            "op": choice(item.get("op"), OPS),
            "right": text(item.get("right")),
        }
        for item in items(value.get("tests"), 10)
        if text(item.get("left"))
    ]
    return {"all": value.get("all") is not False, "tests": tests} if tests else None


def clean_rules(value) -> list[dict]:
    """Styles used only when a condition holds."""
    rules = []
    for item in items(value, 10):
        if when := clean_condition(item.get("when")):
            rules.append(
                {
                    "when": when,
                    "color": colour(item.get("color")),
                    "background": colour(item.get("background")),
                    "weight": item.get("weight") if item.get("weight") in WEIGHTS else 0,
                    "italic": item.get("italic") is True,
                }
            )
    return rules


def rich_text(value: str) -> str:
    """Formatted text from the designer: a few inline tags, tidied. Jinja parts stay as they are."""
    parts = TOKEN.split(value)
    for position in range(0, len(parts), 2):
        out, at = [], 0
        for match in TAG.finditer(parts[position]):
            out.append(
                parts[position][at : match.start()].replace("<", "&lt;").replace(">", "&gt;")
            )
            at = match.end()
            closing, name = match[1], match[2].lower()
            if name not in INLINE:
                continue
            if closing:
                out.append("" if name == "br" else f"</{name}>")
                continue
            if name == "br":
                out.append("<br>")
                continue
            style = ""
            if name == "a":
                found = re.search(r"""href\s*=\s*(["'])(.*?)\1""", match[3], re.S)
                href = found[2].replace("&amp;", "&") if found else ""
                style = f' href="{escape_attribute(href)}"' if LINK.fullmatch(href) else ""
            if name == "span":
                found = re.search(r"""style\s*=\s*(["'])(.*?)\1""", match[3], re.S)
                kept = []
                for rule in (found[2] if found else "").split(";"):
                    prop, _, setting = rule.partition(":")
                    prop, setting = prop.strip().lower(), setting.strip()
                    if prop in INLINE_STYLE and STYLE_VALUE.fullmatch(setting):
                        kept.append(f"{prop}: {setting}")
                style = f' style="{"; ".join(kept)}"' if kept else ""
            out.append(f"<{name}{style}>")
        out.append(parts[position][at:].replace("<", "&lt;").replace(">", "&gt;"))
        parts[position] = "".join(out)
    return "".join(parts)


def escape_attribute(value: str) -> str:
    return value.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")


def clean_style(style: dict) -> dict:
    result = {name: number(style.get(name), *limits) for name, limits in STYLE.items()}
    result |= {name: colour(style.get(name)) for name in ("color", "background", "border")}
    result |= {
        "align": choice(style.get("align"), TEXT_ALIGN, "left"),
        "valign": choice(style.get("valign"), VERTICAL, "top"),
        "weight": style.get("weight") if style.get("weight") in WEIGHTS else 400,
        "shadow": style.get("shadow") is True,
        "italic": style.get("italic") is True,
    }
    result |= {name: number(style.get(name), *limits) for name, limits in MORE_STYLE.items()}
    result |= {name: choice(style.get(name), options) for name, options in CHOICES.items()}
    result |= {name: colour(style.get(name)) for name in ("shadow_color", "background2")}
    pad = style.get("pad")
    result["pad"] = (
        [number(value, 0, 100) for value in pad]
        if isinstance(pad, list) and len(pad) == 4
        else None
    )
    sides = style.get("border_sides")
    result["border_sides"] = (
        "".join(side for side in SIDES if isinstance(sides, str) and side in sides) or SIDES
    )
    return result


def clean_data(data) -> dict | None:
    if not isinstance(data, dict) or not text(data.get("source")):
        return None
    return {
        "source": text(data["source"]),
        "filters": [
            {
                "column": text(item.get("column")),
                "is": item.get("is") is not False,
                "op": choice(
                    item.get("op"), OPS, "is" if item.get("is") is not False else "is not"
                ),
                "value": text(item.get("value")),
            }
            for item in items(data.get("filters"), 20)
            if text(item.get("column"))
        ],
        "sort": text(data.get("sort")),
        "descending": data.get("descending") is True,
        "limit": int(number(data.get("limit"), 0, 100_000)),
    }


def clean_element(item: dict, number_: int) -> dict:
    kind = item.get("type")
    if kind not in TYPES:
        raise DesignError("Unknown element")
    style = item.get("style") if isinstance(item.get("style"), dict) else {}
    result = {
        "name": text(item.get("name"), 100),
        "hidden": item.get("hidden") is True,
        "locked": item.get("locked") is True,
        "show_if": clean_condition(item.get("show_if")),
        "rules": clean_rules(item.get("rules")),
        "id": int(number(item.get("id"), 1, 100_000, number_)),
        "type": kind,
        "x": number(item.get("x"), -1000, 2000),
        "y": number(item.get("y"), -1000, 2000),
        "w": number(item.get("w"), 1, 2000, 50),
        "h": number(item.get("h"), 0.2, 2000, 20),
        "data": clean_data(item.get("data")),
        "style": clean_style(style),
        "css": text(item.get("css"), 5000),
    }
    match kind:
        case "text" | "list":
            result["rich"] = item.get("rich") is True
            result["text"] = text(item.get("text"), MAX_TEXT)
            if result["rich"]:
                result["text"] = rich_text(result["text"])
            if kind == "list":
                result["marker"] = choice(item.get("marker"), MARKERS)
                result["empty"] = text(item.get("empty"))
        case "html":
            result["text"] = text(item.get("text"), MAX_TEXT)
        case "image":
            result["image"] = int(number(item.get("image"), 0, 1e12))
            result["fill"] = item.get("fill") is True
            result["picture"] = item.get("picture") if item.get("picture") in PICTURES else ""
            result["icon"] = item.get("icon") if item.get("icon") in THEMES else ""
            result["highlight"] = text(item.get("highlight"))
            result["highlight_color"] = colour(item.get("highlight_color"))
        case "badge":
            result["value"] = text(item.get("value"))
        case "contents":
            result["columns"] = int(number(item.get("columns"), 1, 6, 1))
            result["stacked"] = item.get("stacked") is True
            result["header"] = colour(item.get("header")) or "#2b4563"
        case "trend":
            result |= {name: text(item.get(name)) for name in ("change", "better")}
            result["caption"] = item.get("caption") is not False
        case "snippet":
            result["snippet"] = int(number(item.get("snippet"), 0, 1e12))
            result["by"] = text(item.get("by"))
            result["columns"] = int(number(item.get("columns"), -1, 20))  # 0 auto, -1 one row
            result["rows"] = int(number(item.get("rows"), 0, 20))  # leave room for this many
            result["gap"] = number(item.get("gap"), 0, 100, 5)
        case "chart":
            result["kind"] = item.get("kind") if item.get("kind") in KINDS else "area"
            result |= {name: text(item.get(name)) for name in ("across", "format", "dashed")}
            result |= {name: text(item.get(name)) for name in ("mark", "line", "rank", "band")}
            result |= {name: item.get(name) is True for name in ("ends", "signs")}
            result["mark_color"] = colour(item.get("mark_color")) or "#5d2381"
            result |= {name: text(str(item.get(name) or "")) for name in ("low", "high")}
            result["legend"] = item.get("legend") is not False
            look = item.get("look") if isinstance(item.get("look"), dict) else {}
            result["look"] = clean_look({**look, **{n: text(look.get(n), 200) for n in LOOK_TEXT}})
            result["series"] = [
                {
                    "column": text(line.get("column")),
                    "label": text(line.get("label")),
                    "color": colour(line.get("color")) or "#5d2381",
                    "style": clean_series_style(line.get("style")),
                }
                for line in items(item.get("series"), 8)
                if text(line.get("column"))
            ]
        case "table":
            result |= {name: text(item.get(name)) for name in ("heading", "group", "mark")}
            result |= {name: item.get(name) is True for name in ("split", "below")}
            result["mark_color"] = colour(item.get("mark_color")) or "#5d2381"
            result["across"] = int(number(item.get("across"), 1, 6, 1))
            result["gap"] = number(item.get("gap"), 0, 100, 8)
            result["stripes"] = item.get("stripes") is not False
            result["header"] = colour(item.get("header")) or "#2b4563"
            result["header_text"] = colour(item.get("header_text")) or "#ffffff"
            result["stripe"] = colour(item.get("stripe")) or "#eeeeee"
            result["lines"] = choice(item.get("lines"), ("", "rows", "grid"))
            result["line_color"] = colour(item.get("line_color")) or "#cccccc"
            result["cell_padding"] = number(item.get("cell_padding"), 0, 10)
            result["columns"] = [
                {
                    name: text(column.get(name))
                    for name in ("text", "label", "better", "change", "spark")
                }
                | {"width": number(column.get("width"), 0, 100)}
                | {"align": column.get("align") if column.get("align") in ALIGN else "center"}
                | {"bold": column.get("bold") is True, "rules": clean_rules(column.get("rules"))}
                for column in items(item.get("columns"), 40)
            ]
    return result


KINDS = (
    "area",
    "line",
    "bar",
    "columns",
    "scatter",
    "pie",
    "donut",
    "small",
    "rank",
    "across",
    "share",
)
NO_AXIS = ("small", "share")
LOOK_TEXT = (
    "title",
    "x_title",
    "y_title",
)  # may hold data, as chips  # these need no column along the bottom


def clean_body(body) -> dict:
    """Keep only what a design can contain, with every value in range."""
    if not isinstance(body, dict):
        raise DesignError("Not a design")
    elements, used = [], set()
    for position, item in enumerate(items(body.get("elements"), MAX_ELEMENTS), 1):
        element = clean_element(item, position)
        while element["id"] in used:
            element["id"] += 1
        used.add(element["id"])
        elements.append(element)
    result = {"elements": elements, "plain": body.get("plain") is True}
    repeat = body.get("repeat")
    if isinstance(repeat, dict) and text(repeat.get("column")) and clean_data(repeat.get("data")):
        result["repeat"] = {
            "data": clean_data(repeat["data"]),
            "column": text(repeat["column"]),
            "mix": repeat.get("mix") is True,
        }
    for name in ("title", "heading"):
        if text(body.get(name)):
            result[name] = text(body[name])
    if sample := clean_data(body.get("sample")):
        result["sample"] = sample
    return result


def clean_theme(theme) -> dict:
    """A report's own font, text colour and colours to choose from."""
    theme = theme if isinstance(theme, dict) else {}
    found = [colour(item) for item in (theme.get("colours") or [])[:12] if isinstance(item, str)]
    return {
        "font": choice(theme.get("font"), CHOICES["font"]),
        "color": colour(theme.get("color")),
        "colours": list(dict.fromkeys(item.lower() for item in found if item)),
    }


def theme_css(theme: dict) -> str:
    theme = clean_theme(theme)
    lines = [f"font-family: {FONTS[theme['font']]};" if theme["font"] else ""]
    lines.append(f"color: {theme['color']};" if theme["color"] else "")
    lines = [line for line in lines if line]
    return f".page {{ {' '.join(lines)} }}" if lines else ""


# From here on: writing the template


def literal(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def field(column: str, row: str = "row") -> str:
    if column.isidentifier() and not keyword.iskeyword(column) and not column.startswith("_"):
        return f"{row}.{column}"
    return f"{row}[{literal(column)}]"


def expression(value: str) -> str:
    """Text that may contain {{ }} as one Jinja expression."""
    if whole := WHOLE.fullmatch(value):
        return whole[1].strip()
    parts = [
        f"({part[2:-2].strip()})" if part.startswith("{{") else literal(part)
        for part in TOKEN.split(value)
        if part
    ]
    return " ~ ".join(parts) or '""'


def escape(value: str) -> str:
    """Escape text for HTML, but leave the Jinja parts alone."""
    parts = TOKEN.split(value)
    for position in range(0, len(parts), 2):
        for symbol, safe in (("&", "&amp;"), ("<", "&lt;"), (">", "&gt;")):
            parts[position] = parts[position].replace(symbol, safe)
    return "".join(parts)


def values(value: str) -> str:
    """One value, or a list of them separated by ;."""
    found = [expression(part.strip()) for part in value.split(";")]
    return found[0] if len(found) == 1 else f"[{', '.join(found)}]"


def condition_code(condition: dict | None) -> str:
    """A Jinja test, such as test(row.value, ">", 5) and test(each, "is", "Fife")."""
    tests = []
    for item in (condition or {}).get("tests", []):
        if item["op"] not in ("is", "is not", "blank", "filled") and not item["right"].strip():
            continue  # not finished yet: a comparison with nothing
        if item["op"] in ("blank", "filled"):
            tests.append(f"test({expression(item['left'])}, {literal(item['op'])})")
        else:
            right = (
                values(item["right"])
                if item["op"] in ("is", "is not")
                else expression(item["right"])
            )
            tests.append(f"test({expression(item['left'])}, {literal(item['op'])}, {right})")
    return f" {'and' if condition['all'] else 'or'} ".join(tests) if tests else ""


def data_call(data: dict) -> str:
    def test(item):
        return f"{literal(item['column'])}: {values(item['value'])}"

    parts = [literal(data["source"])]
    filters = [
        item | {"op": item.get("op") or ("is" if item["is"] else "is not")}
        for item in data["filters"]
    ]
    for name, wanted in (("where", "is"), ("where_not", "is not")):
        if tests := [test(item) for item in filters if item["op"] == wanted]:
            parts.append(f"{name}={{{', '.join(tests)}}}")
    others = [
        item
        for item in filters
        if item["op"] in ("blank", "filled")
        or (item["op"] not in ("is", "is not") and item["value"].strip())
    ]
    if others:
        tests = [
            f"({literal(item['column'])}, {literal(item['op'])}"
            + ("" if item["op"] in ("blank", "filled") else f", {expression(item['value'])}")
            + ")"
            for item in others
        ]
        parts.append(f"tests=[{', '.join(tests)}]")
    if data["sort"]:
        parts.append(f"sort={literal(data['sort'])}")
        if data["descending"]:
            parts.append("descending=true")
    if data["limit"]:
        parts.append(f"limit={data['limit']}")
    return f"data({', '.join(parts)})"


def setting(value: str) -> str:
    """A chart setting: a number, or @column to take it from the data."""
    if value.startswith("@"):
        return field(value[1:], "last")
    try:
        return f"{float(value):g}"
    except ValueError:
        return "none"


def pattern(value: str) -> str:
    return field(value[1:], "last") if value.startswith("@") else literal(value)


def inner(item: dict, size: tuple[str, str], snippets: dict[int, str]) -> str:
    size_arguments = f"width={size[0]}, height={size[1]}"
    match item["type"]:
        case "text":
            return f"<div>{item['text'] if item['rich'] else escape(item['text'])}</div>"
        case "list":
            return listing(item)
        case "html":
            return item["text"]
        case "image":
            if item["icon"]:
                color = (
                    f", color={literal(item['style']['color'])}" if item["style"]["color"] else ""
                )
                return f"{{{{ icon({literal(item['icon'])}{color}) }}}}"
            if item["picture"]:
                options = [literal(item["picture"])]
                if item["style"]["color"]:
                    options.append(f"color={literal(item['style']['color'])}")
                if item["picture"] == "councils" and item["highlight"]:
                    options.append(f"highlight={expression(item['highlight'])}")
                    if item["highlight_color"]:
                        options.append(f"highlight_color={literal(item['highlight_color'])}")
                return f"{{{{ picture({', '.join(options)}) }}}}"
            return f"{{{{ image({item['image']}) }}}}" if item["image"] else ""
        case "badge":
            if not item["value"]:
                return ""
            color = f", color={literal(item['style']['color'])}" if item["style"]["color"] else ""
            return f"{{{{ badge({field(item['value'])}{color}) }}}}"
        case "trend":
            if not item["change"]:
                return ""
            better = field(item["better"]) if item["better"] else "none"
            caption = "" if item["caption"] else ", caption=false"
            return f"{{{{ trend({field(item['change'])}, {better}{caption}) }}}}"
        case "contents":
            return (
                f'<div class="contents{" stacked" if item["stacked"] else ""}">\n'
                "  {% for part in contents %}\n"
                "  {% if part.heading %}<h2>{{ part.heading }}</h2>{% endif %}\n"
                "  {% for page in part.pages %}"
                "<p><b>{{ page.numbers }}</b> <span>{{ page.name }}</span></p>{% endfor %}\n"
                "  {% endfor %}\n</div>"
            )
        case "snippet":
            if item["snippet"] not in snippets:
                return ""
            name = literal(snippets[item["snippet"]])
            if not item["by"]:
                return f"{{{{ snippet({name}, rows, {size_arguments}) }}}}"
            rows = f", lines={item['rows']}" if item["rows"] else ""
            columns = {0: '"auto"', -1: '"one row"'}.get(item["columns"], item["columns"])
            return (
                f"{{{{ repeat({name}, rows, by={literal(item['by'])}, columns={columns}, "
                f"gap={item['gap']:g}{rows}, {size_arguments}) }}}}"
            )
        case "chart":
            if not item["series"] or not (item["across"] or item["kind"] in NO_AXIS):
                return ""
            series = ",\n    ".join(
                f"({literal(line['column'])}, {expression(line['label'] or line['column'])}, "
                f"{literal(line['color'])}"
                + (f", {json.dumps(line['style'])}" if line.get("style") else "")
                + ")"
                for line in item["series"]
            )
            options = [f"kind={literal(item['kind'])}", f"x={literal(item['across'])}"]
            if item["kind"] == "rank" and item["high"].startswith("@"):
                options.append(f"count={literal(item['high'][1:])}")  # can differ each time
            else:
                options += [f"{n}={setting(item[n])}" for n in ("low", "high") if item[n]]
            if item["format"]:
                options.append(f"format={pattern(item['format'])}")
            if item["dashed"]:
                options.append(f"dashed={pattern(item['dashed'])}")
            if item["ends"]:
                options.append("ends=true")
            if item["band"] and item["kind"] in ("area", "line", "columns"):
                options.append(f"band={literal(item['band'])}")
            if item["kind"] == "across":
                if item["mark"]:
                    options.append(f"mark={expression(item['mark'])}")
                    options.append(f"mark_color={literal(item['mark_color'])}")
                options += [f"{n}={literal(item[n])}" for n in ("line", "rank") if item[n]]
                if item["signs"]:
                    options.append("signs=true")
            if not item["legend"]:
                options.append("legend=false")
            look = item.get("look") or LOOK
            if changed := {n: v for n, v in look.items() if v != LOOK[n]}:
                pairs = [
                    f"{literal(n)}: {expression(v) if n in LOOK_TEXT else json.dumps(v)}"
                    for n, v in changed.items()
                ]
                options.append(f"look={{{', '.join(pairs)}}}")
            options.append(size_arguments)
            return f"{{{{ chart(rows, [\n    {series}\n  ], {', '.join(options)}) }}}}"
        case "table":
            return table(item)
    return ""


def listing(item: dict) -> str:
    """A line for each row."""
    line = item["text"] if item["rich"] else escape(item["text"])
    empty = f"{{% else %}}{escape(item['empty'])}" if item["empty"] else ""
    if item["marker"] == "commas":
        return (
            f"<div>{{% for row in rows %}}{line}{{% if not loop.last %}}, {{% endif %}}"
            f"{empty}{{% endfor %}}</div>"
        )
    tag = {"bullets": "ul", "numbers": "ol"}.get(item["marker"])
    if not tag:
        return f"<div>{{% for row in rows %}}<p>{line}</p>{empty}{{% endfor %}}</div>"
    empty = f'{{% else %}}<li class="empty">{escape(item["empty"])}</li>' if item["empty"] else ""
    return f"<{tag}>{{% for row in rows %}}<li>{line}</li>{empty}{{% endfor %}}</{tag}>"


def rule_classes(rules: list[dict], prefix: str) -> str:
    """Classes that apply when each rule's condition holds."""
    return "".join(
        f"{{% if {condition_code(rule['when'])} %}} {prefix}{number_}{{% endif %}}"
        for number_, rule in enumerate(rules, 1)
    )


def rule_css(selector: str, rule: dict) -> str:
    lines = [f"color: {rule['color']};" if rule["color"] else ""]
    lines.append(f"background: {rule['background']};" if rule["background"] else "")
    lines.append(f"font-weight: {rule['weight']};" if rule["weight"] else "")
    lines.append("font-style: italic;" if rule["italic"] else "")
    return f"{selector} {{ {' '.join(line for line in lines if line)} }}\n"


def table(item: dict) -> str:
    def attributes(column):
        width = f" width: {column['width']:g}%;" if column["width"] else ""
        return f' style="text-align: {column["align"]};{width}"'

    def cell(column):
        trend = ""
        if column["change"]:
            better = field(column["better"]) if column["better"] else "none"
            trend = f" {{{{ trend({field(column['change'])}, {better}, caption=false) }}}}"
        spark = f"{{{{ spark({field(column['spark'])}) }}}}" if column["spark"] else ""
        mark = ""
        place = item["columns"].index(column) + 1
        rules = rule_classes(column["rules"], f"c{place}-")
        bold = " bold" if column["bold"] else ""
        if item["mark"]:
            same = f"({expression(column['text'])})|string == ({expression(item['mark'])})|string"
            if rules or bold:
                mark = f' class="{{% if {same} %}}marked{{% endif %}}{bold}{rules}"'
            else:
                mark = f'{{% if {same} %}} class="marked"{{% endif %}}'
        elif rules or bold:
            mark = f' class="{bold.strip()}{rules}"'
        style = f'style="text-align: {column["align"]}"'
        return f"    <td {style}{mark}>{spark}{escape(column['text'])}{trend}</td>"

    heads = "".join(f"<th{attributes(c)}>{escape(c['label'])}</th>" for c in item["columns"])
    cells = "\n".join(cell(column) for column in item["columns"])
    group, title = literal(item["group"]), f"{{{{ {field(item['group'], 'group[0]')} }}}}"
    body = f"  {{% for row in rows %}}<tr>\n{cells}\n  </tr>{{% endfor %}}"
    split = item["split"] and item["group"]
    if item["group"]:
        body = body.replace("in rows", "in group")
    if item["group"] and not split:
        body = (
            f"  {{% for group in rows|groups({group}) %}}\n"
            f'  <tr class="group"><th colspan="{len(item["columns"])}">{title}</th></tr>\n'
            f"{body}\n  {{% endfor %}}"
        )
    start = '<table class="below">' if item["below"] else "<table>"
    result = f"{start}\n  <thead><tr>{heads}</tr></thead>\n  <tbody>\n{body}\n  </tbody>\n</table>"
    if split:
        # A table for each group, so that a page can have many of them, in columns.
        result = (
            f"{{% for group in part|groups({group}) %}}\n"
            f"<section>\n<h3>{title}</h3>\n{result}\n</section>\n{{% endfor %}}"
        )
        if item["heading"]:
            result = (
                f"{{% for part in rows|groups({literal(item['heading'])}) %}}\n"
                f"<h2>{{{{ {field(item['heading'], 'part[0]')} }}}}</h2>\n{result}\n{{% endfor %}}"
            )
        else:
            result = result.replace("in part|", "in rows|")
    if split or item["across"] > 1:
        result = f'<div class="flow">\n{result}\n</div>'
    return result


def element_css(name: str, item: dict, size, percent: bool) -> str:
    style = item["style"]

    def place(value, whole):
        return f"{value / whole * 100:.3f}%" if percent else f"{value:g}mm"

    lines = [
        f"left: {place(item['x'], size[0])}; top: {place(item['y'], size[1])};",
        f"width: {place(item['w'], size[0])}; height: {place(item['h'], size[1])};",
        f"font-size: {style['size']:g}pt;",
    ]
    if style["font"]:
        lines.append(f"font-family: {FONTS[style['font']]};")
    if style["weight"] != 400:
        lines.append(f"font-weight: {style['weight']:g};")
    if style["italic"]:
        lines.append("font-style: italic;")
    for name_, rule in (("decoration", "text-decoration"), ("transform", "text-transform")):
        if style[name_]:
            lines.append(f"{rule}: {style[name_]};")
    if style["letter"]:
        lines.append(f"letter-spacing: {style['letter']:g}pt;")
    if style["line"]:
        lines.append(f"line-height: {style['line']:g};")
    if style["wrap"]:
        lines.append("white-space: nowrap;")
    if style["text_columns"] > 1:
        lines.append(f"columns: {style['text_columns']:g}; column-gap: {style['column_gap']:g}mm;")
    if style["align"] != "left":
        lines.append(f"text-align: {style['align']};")
    if style["valign"] != "top":
        lines.append(f"align-content: {'center' if style['valign'] == 'middle' else 'end'};")
    if style["color"]:
        lines.append(f"color: {style['color']};")
    if style["background2"]:
        start = style["background"] or "transparent"
        lines.append(
            f"background: linear-gradient({style['angle']:g}deg, {start}, {style['background2']});"
        )
    elif style["background"]:
        lines.append(f"background: {style['background']};")
    if style["border"] and style["border_width"]:
        line = f"{style['border_width']:g}mm {style['border_style']} {style['border']}"
        if style["border_sides"] == SIDES:
            lines.append(f"border: {line};")
        else:
            names = dict(zip(SIDES, ("top", "right", "bottom", "left"), strict=True))
            lines += [f"border-{names[side]}: {line};" for side in style["border_sides"]]
    if style["radius"]:
        lines.append(f"border-radius: {style['radius']:g}mm;")
    if style["pad"]:
        lines.append(f"padding: {' '.join(f'{value:g}mm' for value in style['pad'])};")
    elif style["padding"]:
        lines.append(f"padding: {style['padding']:g}mm;")
    if style["shadow"]:
        x, y, blur = (style[f"shadow_{part}"] for part in ("x", "y", "blur"))
        lines.append(
            f"box-shadow: {x:g}mm {y:g}mm {blur:g}mm {style['shadow_color'] or '#dcdcdc'};"
        )
    if style["opacity"] < 100:
        lines.append(f"opacity: {style['opacity'] / 100:g};")
    if style["rotate"]:
        lines.append(f"transform: rotate({style['rotate']:g}deg);")
    if style["overflow"]:
        lines.append("overflow: visible;")
    if item["css"].strip():
        lines.append(item["css"].strip())
    result = f".{name} {{\n  " + "\n  ".join(lines) + "\n}\n"
    if style["wrap"] == "ellipsis":
        result += f".{name} > * {{ overflow: hidden; text-overflow: ellipsis; }}\n"
    for number_, rule in enumerate(item["rules"], 1):
        result += rule_css(f".{name}.rule-{number_}", rule)
    if item["type"] == "list" and item["marker"] in ("bullets", "numbers"):
        result += f".{name} li {{ margin-left: 1.2em; }}\n"
    if item["type"] == "table":
        text_colour = "#fff" if item["header_text"] == "#ffffff" else item["header_text"]
        result += f".{name} thead th {{ background: {item['header']}; color: {text_colour}; }}\n"
        if item["stripes"]:
            stripe = "#eee" if item["stripe"] == "#eeeeee" else item["stripe"]
            result += f".{name} tbody tr:nth-child(even) {{ background: {stripe}; }}\n"
        if item["lines"] == "rows":
            result += f".{name} td {{ border-bottom: .2mm solid {item['line_color']}; }}\n"
        elif item["lines"] == "grid":
            result += f".{name} td, .{name} th {{ border: .2mm solid {item['line_color']}; }}\n"
        if item["cell_padding"]:
            result += f".{name} td, .{name} th {{ padding: {item['cell_padding']:g}mm; }}\n"
        for place, column in enumerate(item["columns"], 1):
            for number_, rule in enumerate(column["rules"], 1):
                result += rule_css(f".{name} td.c{place}-{number_}", rule)
        if any(column["bold"] for column in item["columns"]):
            result += f".{name} td.bold {{ font-weight: 700; }}\n"
        if item["mark"]:
            color = item["mark_color"]
            result += f".{name} .marked {{ outline-color: {color}; color: {color}; }}\n"
        if item["split"] and item["group"]:
            result += f".{name} .flow table {{ border-color: {item['header']}; }}\n"
            result += f".{name} h2 {{ color: {item['header']}; }}\n"
        result += columns_css(f".{name} .flow", item["across"], item["gap"])
    if item["type"] == "contents":
        result += f".{name} h2 {{ background: {item['header']}; }}\n"
        result += f".{name} b {{ color: {item['header']}; }}\n"
        result += columns_css(f".{name} .contents", item["columns"], 10)
    if item["type"] == "image":
        result += f".{name} img {{ object-fit: {'cover' if item['fill'] else 'contain'}; }}\n"
    return result


def columns_css(name: str, columns: int, gap: float) -> str:
    return f"{name} {{ columns: {columns}; column-gap: {gap:g}mm; }}\n" if columns > 1 else ""


def compile_body(body: dict, kind: str, size, snippets: dict[int, str]) -> tuple[str, str]:
    """Return (template, CSS). `snippets` is {id: name}."""
    html, css = [], []
    in_snippet = kind == "snippet"
    for item in body.get("elements", []):
        if item.get("hidden"):
            continue
        # Different names, so that a page's CSS can't reach into a snippet.
        name = (
            f"{item['type']}-{item['id']}" if in_snippet else f"{kind}-{item['type']}-{item['id']}"
        )
        size_here = (f"{item['w']:g}", f"{item['h']:g}")
        if in_snippet:
            size_here = (
                f"box.width * {item['w'] / size[0]:.4g}",
                f"box.height * {item['h'] / size[1]:.4g}",
            )
        content = inner(item, size_here, snippets)
        rules = rule_classes(item["rules"], "rule-")
        tag = f'<div class="item {item["type"]} {name}{rules}">{content}</div>'
        if test := condition_code(item["show_if"]):
            tag = f"{{% if {test} %}}{tag}{{% endif %}}"
        if item["data"]:
            tag = (
                f"{{% with rows = {data_call(item['data'])} %}}"
                f"{{% with row = rows|first_row, last = rows|last_row %}}\n{tag}\n"
                "{% endwith %}{% endwith %}"
            )
        html.append(tag)
        css.append(element_css(name, item, size, in_snippet))
    return "\n\n".join(html) + "\n", "\n".join(css)


def code(design, snippets: dict[int, str]) -> tuple[str, str]:
    if design.use_code:
        return design.html, design.css
    # Designs saved by an older version don't have the newest settings.
    return compile_body(clean_body(design.body), design.kind, design.size, snippets)


def source_name(dataset) -> str:
    """What designs call a dataset. Its id changes on every run of the notebook."""
    return f"{dataset.notebook.name} / {dataset.name}"


def store(design, html: str, body: dict) -> None:
    if (design.html, design.body) != (html, body):
        design.html, design.body, design.version = html, body, design.version + 1
        design.save(update_fields=["html", "body", "version"])


def rename_snippet(designs, old: str, new: str) -> None:
    """Follow a new name in code. The visual design refers to snippets by id."""
    for design in designs:
        html = design.html
        for call in ("snippet", "repeat"):
            html = html.replace(f"{call}({literal(old)}", f"{call}({literal(new)}")
            html = html.replace(f"{call}('{old}'", f"{call}('{new}'")
        store(design, html, design.body)


def rename_notebook(designs, old: str, new: str) -> None:
    old, new = f"{old} / ", f"{new} / "

    def follow(value):
        if isinstance(value, dict):
            return {
                key: new + item.removeprefix(old)
                if key == "source" and isinstance(item, str) and item.startswith(old)
                else follow(item)
                for key, item in value.items()
            }
        return [follow(item) for item in value] if isinstance(value, list) else value

    for design in designs:
        html = design.html.replace(literal(old)[:-1], literal(new)[:-1])
        store(design, html.replace(f"'{old}", f"'{new}"), follow(design.body))
