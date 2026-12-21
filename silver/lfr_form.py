"""Read a council spending return's blank form, months before any council fills it in.

A blank form has no figures, so every box is treated as if it had one: then the reader reports
each name the rules don't know, as it would in the councils' workbooks. Only names beside a
known line or service count, which leaves out the form's own boxes ("Choose your authority")
and its checks. A blank form says nothing about figures, so it never proves a match.
"""

import io
import re
import warnings

import openpyxl

from . import lfr
from .lfr_sheet import ERRORS, is_number, plain

SHEET = "Blank form"
MARKS = ("PASS", "FAIL", *ERRORS)
# Its own checks and helpers, such as "Check: Row 78 must equal Row 15" and
# "CG Value from Last Year". The rules only ignore names like these.
FORM_ONLY = re.compile(r"\b(?:checks?|last year)\b")


def filled(rows) -> list[list]:
    """Every box of a line as if it had a figure. A line has a figure or a check beside it."""
    found = []
    for row in rows:
        row = list(row)
        label = next((n for n, v in enumerate(row) if isinstance(v, str) and v.strip()), len(row))
        beside = row[label + 1 :]
        if any(is_number(v) or (isinstance(v, str) and v.strip() in MARKS) for v in beside):
            row = row[: label + 1] + [1 if v is None or is_number(v) else v for v in beside]
        found.append(row)
    return found


def sheet_for(book, code: str):
    wanted = f"lfr{code}"
    return next(
        (sheet for sheet in book.worksheets if plain(sheet.title).replace(" ", "") == wanted), None
    )


def read(content: bytes, code: str, year: str, pack: dict) -> lfr.Reading | None:
    """What the form asks for in one return, or None if it has no sheet for it."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # openpyxl's, about headers and footers
        book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        sheet = sheet_for(book, code)
        if sheet is None:
            return None
        reading = lfr.Reading()
        lfr.read_sheet(filled(sheet.values), SHEET, lfr.Rules(pack, code), year, reading)
    for key in list(reading.unknown):
        if key not in reading.strange or FORM_ONLY.search(key[1].split(" > ")[-1]):
            del reading.unknown[key]
    reading.strange.clear()  # the filled-in figures mean nothing
    return reading
