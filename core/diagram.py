"""The data map as a database diagram, drawn on the server as SVG.

Each source's tables sit in a dashed box with the source's name. The shared tables (councils,
periods) are in the middle, and a line runs from each table's key field to the field it joins.
The page also lists the same tables and joins as a table, for screen readers and for printing.
"""

from dataclasses import dataclass, field
from html import escape

WIDTH = 1240
TABLE_W, ROW, HEAD, PAD, GAP = 250, 18, 26, 14, 18
SHARED_X = (WIDTH - TABLE_W) // 2


@dataclass
class Field:
    name: str
    joins: str = ""  # the shared table it joins: "councils" or "periods"
    key: bool = False


@dataclass
class Table:
    title: str
    fields: list[Field]
    href: str = ""
    note: str = ""  # such as how many figures
    box: tuple = ()  # x, y, w, h once placed
    anchor: str = ""  # its id on the page, for deep links

    def height(self) -> int:
        return HEAD + ROW * len(self.fields) + (ROW if self.note else 0) + 6

    def row_y(self, index: int) -> float:
        return self.box[1] + HEAD + ROW * index + ROW / 2 + 2


@dataclass
class Source:
    title: str
    tables: list[Table] = field(default_factory=list)
    box: tuple = ()


def place_column(sources: list[Source], x: int, top: int) -> int:
    y = top
    for source in sources:
        inner = y + HEAD + 4
        for table in source.tables:
            table.box = (x + PAD, inner, TABLE_W, table.height())
            inner += table.height() + 10
        source.box = (x, y, TABLE_W + 2 * PAD, inner - y + 4)
        y = inner + GAP
    return y


def draw(left: list[Source], right: list[Source], shared: list[Table]) -> tuple[str, int]:
    """The SVG, and its height. Sources go in two columns either side of the shared tables."""
    top = 40
    bottom = max(
        place_column(left, 10, top), place_column(right, WIDTH - TABLE_W - 2 * PAD - 10, top)
    )
    total = sum(t.height() for t in shared) + 60 * (len(shared) - 1)
    y = max(top, (bottom - total) // 2)
    for table in shared:
        table.box = (SHARED_X, y, TABLE_W, table.height())
        y += table.height() + 60
    height = max(bottom, y) + 10
    parts = [
        f'<text class="col" x="{10}" y="22">Sources</text>',
        f'<text class="col" x="{SHARED_X}" y="22">Shared by every source</text>',
        f'<text class="col" x="{WIDTH - TABLE_W - 2 * PAD - 10}" y="22">Sources</text>',
    ]
    targets = {t.title.lower(): t for t in shared}
    lines = []
    for column, side in ((left, "left"), (right, "right")):
        for source in column:
            x, y0, w, h = source.box
            parts.append(
                f'<rect class="source" x="{x}" y="{y0}" width="{w}" height="{h}" rx="10"/>'
            )
            parts.append(
                f'<text class="source-name" x="{x + PAD}" y="{y0 + 18}">'
                f"{escape(source.title)}</text>"
            )
            for table in source.tables:
                parts.append(box(table))
                for index, item in enumerate(table.fields):
                    target = targets.get(item.joins)
                    if not target:
                        continue
                    start_x = table.box[0] + (TABLE_W if side == "left" else 0)
                    end_x = target.box[0] + (0 if side == "left" else TABLE_W)
                    end_y = target.row_y(0)
                    start_y = table.row_y(index)
                    bend = (end_x - start_x) / 2
                    lines.append(
                        f'<path class="join j-{item.joins}" d="M{start_x},{start_y:.1f} '
                        f"C{start_x + bend:.1f},{start_y:.1f} {end_x - bend:.1f},{end_y:.1f} "
                        f'{end_x},{end_y:.1f}"><title>{escape(table.title)}: {escape(item.name)} '
                        f"joins {escape(target.title)}</title></path>"
                    )
    parts = lines + parts + [box(t, shared=True) for t in shared]
    return (
        f'<svg class="diagram" viewBox="0 0 {WIDTH} {height}" role="img" '
        'aria-labelledby="map-title">'
        f"{''.join(parts)}</svg>",
        height,
    )


def fit(text: str, room: int) -> str:
    """Short enough for its box. A name's last part tells similar tables apart, so it stays."""
    if len(text) <= room:
        return text
    head, comma, tail = text.rpartition(", ")
    if comma and len(tail) + 3 < room * 2 // 3:
        return head[: room - len(tail) - 3].rstrip(" ,;") + "…, " + tail
    return text[: room - 1].rstrip(" ,;") + "…"


def box(table: Table, shared: bool = False) -> str:
    x, y, w, h = table.box
    kind = "table shared" if shared else "table"
    head = f"<title>{escape(table.title)}</title>{escape(fit(table.title, 34))}"
    title = (
        f'<a href="{escape(table.href)}"><text class="table-name" x="{x + 10}" y="{y + 17}">'
        f"{head}</text></a>"
        if table.href
        else f'<text class="table-name" x="{x + 10}" y="{y + 17}">{head}</text>'
    )
    parts = [
        f'<g class="{kind}"{f' id="{escape(table.anchor)}"' if table.anchor else ""}>'
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6"/>',
        f'<rect class="head" x="{x}" y="{y}" width="{w}" height="{HEAD}" rx="6"/>',
        f'<rect class="head" x="{x}" y="{y + HEAD - 6}" width="{w}" height="6"/>',
        title,
    ]
    for index, item in enumerate(table.fields):
        mark = "◆ " if item.key else ("→ " if item.joins else "")
        cls = "field join-field" if item.joins else "field"
        parts.append(
            f'<text class="{cls}" x="{x + 10}" y="{table.row_y(index) + 4:.1f}">'
            f"{escape(fit(mark + item.name, 40))}</text>"
        )
    if table.note:
        parts.append(
            f'<text class="note" x="{x + 10}" y="{table.row_y(len(table.fields)) + 4:.1f}">'
            f"<title>{escape(table.note)}</title>{escape(fit(table.note, 37))}</text>"
        )
    parts.append("</g>")
    return "".join(parts)
