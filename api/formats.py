"""Writes rows as JSON, XML or CSV, and describes the tables for programs such as Power BI."""

import csv
import io
import json
import math
import re
from xml.sax.saxutils import escape, quoteattr

from .tables import Column, Table

NAMESPACE = "Benchmarking"
NOT_XML = re.compile("[^\t\n\r\u0020-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def xml_text(text: str) -> str:
    return escape(NOT_XML.sub("", text))


def plain(value):
    """JSON has no infinity, so OData uses text for it."""
    if isinstance(value, float) and not math.isfinite(value):
        return "NaN" if math.isnan(value) else "INF" if value > 0 else "-INF"
    return value


def json_rows(columns: list[Column], rows) -> list[dict]:
    return [
        {column.name: plain(column.read(value)) for column, value in zip(columns, row, strict=True)}
        for row in rows
    ]


def as_text(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(plain(value))


def xml_parts(table: Table, columns: list[Column], rows, count: int | None):
    total = "" if count is None else f' count="{count}"'
    yield '<?xml version="1.0" encoding="UTF-8"?>\n'
    yield f'<rows table={quoteattr(table.name)}{total} xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">\n'
    for row in rows:
        cells = []
        for column, value in zip(columns, row, strict=True):
            if value is None:
                cells.append(f'<{column.name} xsi:nil="true"/>')
            else:
                text = xml_text(as_text(column.read(value)))
                cells.append(f"<{column.name}>{text}</{column.name}>")
        yield f"<row>{''.join(cells)}</row>\n"
    yield "</rows>\n"


def csv_parts(columns: list[Column], rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(column.name for column in columns)
    for row in rows:
        writer.writerow(
            "" if value is None else as_text(column.read(value))
            for column, value in zip(columns, row, strict=True)
        )
        if buffer.tell() > 1 << 16:
            yield buffer.getvalue()
            buffer.seek(0)
            buffer.truncate()
    yield buffer.getvalue()


def service_document(root: str, tables: dict[str, Table]) -> str:
    sets = [
        {"name": table.name, "title": table.title, "kind": "EntitySet", "url": table.name}
        for table in tables.values()
    ]
    return json.dumps({"@odata.context": f"{root}$metadata", "value": sets})


def metadata(tables: dict[str, Table]) -> str:
    """The tables and their columns, in OData's own XML (CSDL)."""
    types, sets = [], []
    for table in tables.values():
        keys = "".join(f'<PropertyRef Name="{name}"/>' for name in table.key)
        columns = "".join(
            f'<Property Name="{column.name}" Type="{column.type}"'
            f"{' Nullable="false"' if column.name in table.key else ''}/>"
            for column in table.columns
        )
        types.append(f'<EntityType Name="{table.name}_row"><Key>{keys}</Key>{columns}</EntityType>')
        sets.append(f'<EntitySet Name="{table.name}" EntityType="{NAMESPACE}.{table.name}_row"/>')
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<edmx:Edmx Version="4.0" xmlns:edmx="http://docs.oasis-open.org/odata/ns/edmx">'
        f'<edmx:DataServices><Schema Namespace="{NAMESPACE}" '
        'xmlns="http://docs.oasis-open.org/odata/ns/edm">'
        f'{"".join(types)}<EntityContainer Name="Container">{"".join(sets)}</EntityContainer>'
        "</Schema></edmx:DataServices></edmx:Edmx>"
    )
