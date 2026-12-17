"""Spreadsheet-style number formats, as used by Spatial Hub: 0.0%, £#,###, 0.0 "pp"."""

import re

NUMBER = re.compile(r"[#0][#0,]*(?:\.([#0]+))?|\.([#0]+)")
QUOTED = re.compile(r"\"([^\"]*)\"|'([^']*)'")


def split(pattern: str):
    """Return (before, number pattern, after) or None if there is no number in it."""
    # Hide quoted text, so a 0 inside it isn't taken for a digit.
    hidden = QUOTED.sub(lambda match: "\0" * len(match[0]), pattern)
    if not (match := NUMBER.search(hidden)):
        return None
    clean = lambda part: QUOTED.sub(lambda m: m[1] or m[2] or "", part)  # noqa: E731
    return clean(pattern[: match.start()]), match, clean(pattern[match.end() :])


def is_valid(pattern: str) -> bool:
    return split(pattern) is not None


def format_number(value: float | None, pattern: str) -> str:
    if value is None:
        return ""
    if not (parts := split(pattern)):
        return f"{value:,.2f}"
    before, match, after = parts
    if "%" in before + after:
        value *= 100
    decimals = match[1] or match[2] or ""
    return write(value, parts, len(decimals), len(decimals) - len(decimals.rstrip("#")))


def write(value: float, parts, decimals: int, optional: int = 0) -> str:
    before, match, after = parts
    text = f"{abs(value):{',' if ',' in match[0] else ''}.{decimals}f}"
    while optional and text.endswith("0"):
        text, optional = text[:-1], optional - 1
    text = text.rstrip(".") if decimals else text
    negative = value < 0 and any(digit in text for digit in "123456789")
    return f"{'-' if negative else ''}{before}{text}{after}"


def format_ticks(values: list[float], pattern: str) -> list[str]:
    """Labels for an axis: the same format, with only the decimals these numbers need."""
    parts = split(pattern) or split("#,##0")
    if "%" in parts[0] + parts[2]:
        values = [value * 100 for value in values]
    decimals = next(
        (n for n in range(8) if all(abs(round(v, n) - v) < 1e-9 * max(1, abs(v)) for v in values)),
        8,
    )
    return [write(value, parts, decimals) for value in values]
