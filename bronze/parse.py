"""Turn a published file into rows of text, with nothing dropped or cleaned.

Old versions are read from their saved originals with this too, so a change here that alters
the text of a cell would change history. `storage.compact` checks before relying on it.
"""

import csv
import io
from collections.abc import Iterator
from datetime import date, datetime

import openpyxl


class NotTheFile(ValueError):
    """The site sent something else, such as an error page. Worth trying again later."""


def cell_text(value) -> str:
    if value is None:
        return ""
    return value.isoformat() if isinstance(value, date | datetime) else str(value)


def lines(content: bytes, file_format: str) -> tuple[str, Iterator[list[str]]]:
    """Return (encoding, every line as cells, the header first)."""
    if file_format == "xlsx":
        book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        if len(book.sheetnames) != 1:
            raise ValueError(f"Expected one sheet, found {book.sheetnames}")
        return "xlsx", ([cell_text(v) for v in row] for row in book.worksheets[0].values)
    if content.lstrip()[:1] == b"<":
        raise NotTheFile("Got a web page instead of a CSV file")
    try:
        encoding, text = "utf-8", content.decode("utf-8-sig")
    except UnicodeDecodeError:
        encoding, text = "cp1252", content.decode("cp1252")
    return encoding, csv.reader(io.StringIO(text, newline=""))


def parse(content: bytes, file_format: str) -> tuple[str, list[str], list[list[str]]]:
    """Return (encoding, columns, rows) with every cell as text, nothing dropped."""
    encoding, found = lines(content, file_format)
    table = list(found)
    if len(table) < 2:
        raise ValueError("The file has no data rows")
    return encoding, table[0], table[1:]
