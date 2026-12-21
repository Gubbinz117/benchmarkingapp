"""Turn a published file into rows of text, with nothing dropped or cleaned.

Old versions are read from their saved originals with this too, so a change here that alters
the text of a cell would change history. `storage.compact` checks before relying on it.
"""

import csv
import io
import re
from collections.abc import Iterator
from datetime import date, datetime
from itertools import islice

import openpyxl


class NotTheFile(ValueError):
    """The site sent something else, such as an error page. Worth trying again later."""


def cell_text(value) -> str:
    if value is None:
        return ""
    return value.isoformat() if isinstance(value, date | datetime) else str(value)


MARKER = re.compile(r"\[(?:note\s*\d+|[a-z]|\d+)\]", re.IGNORECASE)  # such as [r] or [Note 29]
SEARCHED = 50  # lines at the top of each sheet where the header may be


def normalise(name: str) -> str:
    """For comparing names: case, spaces, punctuation and footnote markers don't matter."""
    name = MARKER.sub("", name).casefold()
    return "".join(character for character in name if character.isalnum())


def is_workbook(content: bytes, file_format: str) -> bool:
    """By what the file is, not its name: publishers switch between CSV and Excel."""
    if content[:4] == b"\xd0\xcf\x11\xe0":
        raise ValueError("It's an old Excel file (.xls), which can't be read")
    if content[:4] == b"PK\x03\x04":
        return True
    if content.lstrip(b"\xef\xbb\xbf \r\n\t")[:1] == b"<":
        raise NotTheFile(f"Got a web page instead of the {file_format} file")
    return False


def sheets(content: bytes, file_format: str) -> tuple[str, dict[str, Iterator[list[str]]]]:
    """Return (encoding, {sheet name: its lines as cells}). A CSV file is one sheet named ""."""
    if is_workbook(content, file_format):
        book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        return "xlsx", {
            sheet.title: ([cell_text(value) for value in row] for row in sheet.values)
            for sheet in book.worksheets
        }
    try:
        encoding, text = "utf-8", content.decode("utf-8-sig")
    except UnicodeDecodeError:
        encoding, text = "cp1252", content.decode("cp1252")
    return encoding, {"": csv.reader(io.StringIO(text, newline=""))}


def find_table(content: bytes, file_format: str, known: set[str]) -> dict | None:
    """Where the table starts: {"sheet", "line"}, or None for line 1 of the only sheet.

    The header is the line with the most `known` names (normalised) in it. The answer is saved
    with the version, so rules that change later never change how an old version reads.
    """
    _, found = sheets(content, file_format)
    best, places, tops = 0, [], {}
    for name, all_lines in found.items():
        tops[name] = list(islice(all_lines, SEARCHED))
        scores = [len(known & {normalise(cell) for cell in line}) for line in tops[name]]
        if scores and max(scores) >= max(best, 1):
            if max(scores) > best:
                best, places = max(scores), []
            places.append((name, scores.index(best) + 1))
    if len(found) == 1:
        (top,) = tops.values()
        if best < 2 or places[0][1] == 1:  # one known name could be chance
            filled = [sum(1 for cell in line if cell.strip()) for line in top]
            if best < 2 and filled and filled[0] < max(filled) / 2:
                raise ValueError("Can't tell which line holds the column names")
            return None
    elif best < 2:
        raise ValueError(f"Can't tell which sheet holds the table: {list(found)}")
    elif len(places) > 1:
        raise ValueError(f"More than one sheet could hold the table: {[p[0] for p in places]}")
    return {"sheet": places[0][0], "line": places[0][1]}


def lines(
    content: bytes, file_format: str, place: dict | None = None
) -> tuple[str, Iterator[list[str]]]:
    """Return (encoding, every line as cells, the header first)."""
    encoding, found = sheets(content, file_format)
    if place:
        return encoding, islice(found[place["sheet"]], place["line"] - 1, None)
    if len(found) != 1:
        raise ValueError(f"Expected one sheet, found {list(found)}")
    return encoding, next(iter(found.values()))


def parse(
    content: bytes, file_format: str, place: dict | None = None
) -> tuple[str, list[str], list[list[str]]]:
    """Return (encoding, columns, rows) with every cell as text, and no row dropped."""
    encoding, found = lines(content, file_format, place)
    table = list(found)
    if len(table) < 2:
        raise ValueError("The file has no data rows")
    return encoding, table[0], table[1:]
