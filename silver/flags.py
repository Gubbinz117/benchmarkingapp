"""Flags in plain words (user's pick): the symbols publishers put beside or in place of a figure.

Bracketed symbols are the Government Statistical Service's standard ones ("Symbols in tables,
definitions and how to use them"), so they mean the same in every source that uses them.
Bare letters and signs vary between publishers: only what's certain is said, and otherwise the
symbol is shown as the source has it. A source's own meanings can go in BY_SOURCE.
"""

STANDARD = {
    "[b]": "break in the series",
    "[c]": "confidential",
    "[e]": "estimate",
    "[f]": "forecast",
    "[low]": "rounds to zero",
    "[p]": "provisional",
    "[r]": "revised",
    "[u]": "low reliability",
    "[w]": "too few to show",
    "[x]": "not available",
    "[z]": "not applicable",
    "<4": "fewer than 4",
    "na": "not available",
    "n/a": "not available",
    "low": "rounds to zero",
    # Period notes keep the letter alone: "2025 [p]" is stored as p (tidy.py, engines 10 and 13).
    "p": "provisional",
    "r": "revised",
    "n": "see the source's note",
    # The older form of the same standard, without brackets.
    "c": "confidential",
    "x": "not available",
    "z": "not applicable",
}
BY_SOURCE: dict[str, dict[str, str]] = {
    # The Scottish Household Survey's tables say "[u] means too few answers" (packs/shs/1.json).
    "shs": {"[u]": "too few answers"},
}


def words(flag: str, source: str = "") -> str:
    """The flag in plain words, or as the source has it where its meaning isn't certain."""
    flag = (flag or "").strip()
    if not flag:
        return ""
    known = BY_SOURCE.get(source, {}).get(flag) or STANDARD.get(flag.casefold())
    return known or f"marked {flag} in the source"
