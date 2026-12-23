"""Download any card (user's pick): a chart card's figures as CSV or Excel, as numbers, with
what they are, where they're from and their terms. Built from the same card the page shows."""

import csv
import io

from django.http import HttpResponse
from django.utils.text import slugify

from .share import OWN_TERMS

OGL = "Open Government Licence v3.0"


def terms(source: str) -> str:
    return OWN_TERMS.get(source, OGL)


def table_of(item: dict, council: str, address: str) -> list[list]:
    """The card as rows: a heading, the periods across, one line per series, the range."""
    labels = [head[0] for head in item["heads"]]
    rows = [[item["title"]]]
    if item.get("unit"):
        rows.append([f"Unit: {item['unit']}"])
    rows.append(["", *labels])
    for series, _ in item["rows"]:
        rows.append([series.label, *series.values])
    if band := item.get("band_values"):
        label, pairs = band
        rows.append([f"{label}: lowest", *[low for low, _ in pairs]])
        rows.append([f"{label}: highest", *[high for _, high in pairs]])
    rows.append([])
    source = item.get("source_name") or item.get("source") or ""
    if source:
        rows.append([f"Source: {source}. {terms(item.get('source', ''))}."])
    rows.append(["Medians are worked out by the Benchmarking App from every council's figure."])
    rows.append([f"From {address}"])
    return rows


def respond(item: dict, council: str, address: str, kind: str) -> HttpResponse:
    rows = table_of(item, council, address)
    name = slugify(f"{council} {item['title']}")[:80] or "figures"
    if kind == "xlsx":
        from openpyxl import Workbook

        book = Workbook()
        sheet = book.active
        sheet.title = "Figures"
        for row in rows:
            sheet.append(row)
        sheet.column_dimensions["A"].width = 40
        data = io.BytesIO()
        book.save(data)
        response = HttpResponse(
            data.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = f'attachment; filename="{name}.xlsx"'
        return response
    out = io.StringIO()
    writer = csv.writer(out)
    for row in rows:
        writer.writerow(["" if v is None else v for v in row])
    response = HttpResponse("\ufeff" + out.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{name}.csv"'
    return response
