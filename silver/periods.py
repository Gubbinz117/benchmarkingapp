"""The period each LGBF figure really covers, for an LGBF year label. No Django here.

The LGBF writes every year as a split year, such as 2024-25, even where its source counts a
calendar year (ENV06: 2024), a month (ECON12a: March 2025), a day (CHN18: 31 December 2025)
or several survey years pooled (CHN10: 2022 to 2024). The user's decision (2026-12-21):
correct the labels in silver. The figures never change, and the LGBF's label is kept beside
the period, as it lines indicators up for ranks and averages.

Rules come from the LGBF pack's `periods`, by indicator. Each says how it's known: `proved`
against the source's own figures, or `stated` by the LGBF's metadata or by publication dates.
A year with no rule keeps its label, and says the period isn't confirmed. A rule whose basis is
`unknown` knows only the years it lists, as for broadband, whose release changes between years.
"""

import re

KINDS = {"financial", "academic", "calendar", "month", "date", "pooled"}
BASES = {"proved", "stated"}
YEAR = re.compile(r"^(\d{4})-(\d{2})$")
STATED = {"Financial Year": "financial", "Academic Year": "academic"}


class ShapeError(ValueError):
    pass


def validate(periods) -> None:
    """Raise ShapeError unless the pack's `periods` have exactly the allowed shape."""

    def need(ok, message):
        if not ok:
            raise ShapeError(message)

    need(isinstance(periods, dict) and len(periods) <= 500, "periods must be an object")
    allowed = {"kind", "from", "month", "day", "span", "of", "skip", "basis", "years", "note"}
    for code, rule in periods.items():
        where = f"periods.{code}"
        need(isinstance(code, str) and re.match(r"^[\w&]{2,20}$", code), f"{where}: bad code")
        need(isinstance(rule, dict) and set(rule) <= allowed, f"{where} has unknown parts")
        need(rule.get("kind") in KINDS, f"{where}.kind is unknown")
        need(rule.get("basis") in BASES | {"unknown"}, f"{where}.basis: proved, stated or unknown")
        need(rule.get("from", "start") in ("start", "end"), f"{where}.from must be start or end")
        month = rule.get("month", 1)
        need(type(month) is int and 1 <= month <= 12, f"{where}.month must be 1 to 12")
        need(re.match(r"^\d\d-\d\d$", str(rule.get("day", "01-01"))), f"{where}.day: MM-DD")
        span = rule.get("span", 1)
        need(type(span) is int and 1 <= span <= 10, f"{where}.span must be 1 to 10")
        need(rule.get("of", "calendar") in ("calendar", "financial"), f"{where}.of is unknown")
        skip = rule.get("skip", [])
        need(isinstance(skip, list) and all(re.match(r"^\d{4}$", str(s)) for s in skip),
             f"{where}.skip must list years")  # fmt: skip
        need(isinstance(rule.get("note", ""), str) and len(rule.get("note", "")) <= 500,
             f"{where}.note is too long")  # fmt: skip
        years = rule.get("years", {})
        need(isinstance(years, dict), f"{where}.years must be an object")
        for year, exact in years.items():
            need(YEAR.match(str(year)), f"{where}.years: {str(year)[:10]!r} isn't an LGBF year")
            need(exact is None or (isinstance(exact, dict) and set(exact) == {"period", "basis"}
                                   and exact["basis"] in BASES
                                   and re.match(r"^[\d+-]{4,40}$", str(exact["period"]))),
                 f"{where}.years.{year} must be null or a period and its basis")  # fmt: skip


def label(code: str, year: str, rules: dict, stated: str = "") -> tuple[str, str, str]:
    """(period, its kind, how it's known) for one LGBF year. `stated` is the metadata's period.

    Periods are written 2024 (calendar), 2024-25 (financial or academic), 2025-03 (a month),
    2025-12-31 (a day), and pooled years joined by +, such as 2022+2023+2024.
    """
    match = YEAR.match(year or "")
    rule = rules.get(code)
    if rule is None:
        kind = STATED.get(stated.strip(), "")
        return year, kind, "stated" if kind and match else ""
    if not match:
        return year, "", ""
    years = rule.get("years", {})
    if year in years:
        exact = years[year]
        if exact is None:
            return year, "", ""  # this year fits no rule
        return exact["period"], rule["kind"], exact["basis"]
    if rule["basis"] == "unknown":
        return year, "", ""  # only the years listed are known
    start = int(match[1])
    end = start + 1
    pick = start if rule.get("from", "start") == "start" else end
    kind = rule["kind"]
    if kind in ("financial", "academic"):
        found = year
    elif kind == "calendar":
        found = str(pick)
    elif kind == "month":
        found = f"{pick}-{rule.get('month', 1):02d}"
    elif kind == "date":
        found = f"{pick}-{rule.get('day', '01-01')}"
    else:  # pooled: the `span` years up to this one, skipping years with no survey
        skip, chosen, each = {int(s) for s in rule.get("skip", [])}, [], pick
        while len(chosen) < rule.get("span", 1) and each > pick - 20:
            if each not in skip:
                chosen.append(each)
            each -= 1
        if rule.get("of", "calendar") == "financial":
            found = "+".join(f"{y - 1}-{y % 100:02d}" for y in sorted(chosen))
        else:
            found = "+".join(str(y) for y in sorted(chosen))
    return found, kind, rule["basis"]


MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")  # fmt: skip


def shown(period: str, kind: str) -> str:
    """A period as people read it: 2024, March 2025, 31 December 2025, 2022 to 2024."""
    if kind == "month" and re.match(r"^\d{4}-\d\d$", period):
        return f"{MONTHS[int(period[5:]) - 1]} {period[:4]}"
    if kind == "date" and re.match(r"^\d{4}-\d\d-\d\d$", period):
        return f"{int(period[8:])} {MONTHS[int(period[5:7]) - 1]} {period[:4]}"
    if kind == "pooled" and "+" in period:
        parts = period.split("+")
        numbers = [int(p[:4]) for p in parts]
        if numbers == list(range(numbers[0], numbers[0] + len(numbers))):
            return f"{parts[0]} to {parts[-1]}"
        return ", ".join(parts[:-1]) + f" and {parts[-1]}"
    return period
