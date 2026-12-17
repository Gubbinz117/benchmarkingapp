"""Turn a visual design into a Jinja2 template and CSS that people can read and edit.

A design's body is {"elements": [...], "repeat": {...}, "sample": {...}, "plain": bool}.
`repeat` (pages) makes one page for each value of a column, `sample` (snippets) is the data
shown while designing, and `plain` leaves out what appears on every page. Pages also have a
`title`, if it isn't their name, and a `heading` to go under in the contents.
"""

import json
import keyword
import re

from .pictures import NAMES as PICTURES

TYPES = ("text", "image", "chart", "table", "trend", "badge", "snippet", "contents", "html")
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


def clean_data(data) -> dict | None:
    if not isinstance(data, dict) or not text(data.get("source")):
        return None
    return {
        "source": text(data["source"]),
        "filters": [
            {
                "column": text(item.get("column")),
                "is": item.get("is") is not False,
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
        "id": int(number(item.get("id"), 1, 100_000, number_)),
        "type": kind,
        "x": number(item.get("x"), -1000, 2000),
        "y": number(item.get("y"), -1000, 2000),
        "w": number(item.get("w"), 1, 2000, 50),
        "h": number(item.get("h"), 0.2, 2000, 20),
        "data": clean_data(item.get("data")),
        "style": {name: number(style.get(name), *limits) for name, limits in STYLE.items()}
        | {name: colour(style.get(name)) for name in ("color", "background", "border")}
        | {
            "align": style.get("align") if style.get("align") in ALIGN else "left",
            "valign": style.get("valign") if style.get("valign") in VERTICAL else "top",
            "weight": style.get("weight") if style.get("weight") in WEIGHTS else 400,
            "shadow": style.get("shadow") is True,
        },
        "css": text(item.get("css"), 5000),
    }
    match kind:
        case "text" | "html":
            result["text"] = text(item.get("text"), MAX_TEXT)
        case "image":
            result["image"] = int(number(item.get("image"), 0, 1e12))
            result["fill"] = item.get("fill") is True
            result["picture"] = item.get("picture") if item.get("picture") in PICTURES else ""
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
            result["series"] = [
                {
                    "column": text(line.get("column")),
                    "label": text(line.get("label")),
                    "color": colour(line.get("color")) or "#5d2381",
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
            result["columns"] = [
                {
                    name: text(column.get(name))
                    for name in ("text", "label", "better", "change", "spark")
                }
                | {"width": number(column.get("width"), 0, 100)}
                | {"align": column.get("align") if column.get("align") in ALIGN else "center"}
                for column in items(item.get("columns"), 40)
            ]
    return result


KINDS = ("area", "line", "bar", "columns", "small", "rank", "across", "share")
NO_AXIS = ("small", "share")  # these need no column along the bottom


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


def data_call(data: dict) -> str:
    def test(item):
        values = [expression(part.strip()) for part in item["value"].split(";")]
        value = values[0] if len(values) == 1 else f"[{', '.join(values)}]"
        return f"{literal(item['column'])}: {value}"

    parts = [literal(data["source"])]
    for name, wanted in (("where", True), ("where_not", False)):
        if tests := [test(item) for item in data["filters"] if item["is"] is wanted]:
            parts.append(f"{name}={{{', '.join(tests)}}}")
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
            return f"<div>{escape(item['text'])}</div>"
        case "html":
            return item["text"]
        case "image":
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
                f"{literal(line['color'])})"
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
            options.append(size_arguments)
            return f"{{{{ chart(rows, [\n    {series}\n  ], {', '.join(options)}) }}}}"
        case "table":
            return table(item)
    return ""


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
        if item["mark"]:
            same = f"({expression(column['text'])})|string == ({expression(item['mark'])})|string"
            mark = f'{{% if {same} %}} class="marked"{{% endif %}}'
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
    if style["weight"] != 400:
        lines.append(f"font-weight: {style['weight']:g};")
    if style["align"] != "left":
        lines.append(f"text-align: {style['align']};")
    if style["valign"] != "top":
        lines.append(f"align-content: {'center' if style['valign'] == 'middle' else 'end'};")
    for name_, rule in (("color", "color"), ("background", "background")):
        if style[name_]:
            lines.append(f"{rule}: {style[name_]};")
    if style["border"] and style["border_width"]:
        lines.append(f"border: {style['border_width']:g}mm solid {style['border']};")
    if style["radius"]:
        lines.append(f"border-radius: {style['radius']:g}mm;")
    if style["padding"]:
        lines.append(f"padding: {style['padding']:g}mm;")
    if style["shadow"]:
        lines.append("box-shadow: 0.2mm 0.5mm 0 #dcdcdc;")
    if item["css"].strip():
        lines.append(item["css"].strip())
    result = f".{name} {{\n  " + "\n  ".join(lines) + "\n}\n"
    if item["type"] == "table":
        result += f".{name} thead th {{ background: {item['header']}; color: #fff; }}\n"
        if item["stripes"]:
            result += f".{name} tbody tr:nth-child(even) {{ background: #eee; }}\n"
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
        tag = f'<div class="item {item["type"]} {name}">{content}</div>'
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
