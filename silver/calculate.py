"""Ranks, changes and averages for one indicator. No database access here.

The method follows the SC-TPP/LGBF notebook, with two differences: a change is
divided by the size of the earlier value, so a negative start doesn't flip its
sign, and percentages always get a change, even from 0.
"""

from collections import defaultdict
from statistics import fmean, median

SCOTLAND = "Scotland"
COMPARED = {
    "value": "value",
    "numerator": "scaled_numerator",
    "denominator": "scaled_denominator",
}
POSITIONS = ("scot_rank", "scot_pct", "family_rank", "family_pct")


def ranks(rows: list[dict], aim: str, target: float | None) -> list[int | None]:
    """Position of each row, best first. Equal figures share the better position."""
    if aim == "lower":
        scores = [row["value"] for row in rows]
    elif aim == "higher":
        scores = [-row["value"] for row in rows]
    elif aim == "target" and target is not None:
        scores = [round(abs(row["value"] - target), 10) for row in rows]
    else:
        return [None] * len(rows)
    ordered = sorted(scores)
    return [ordered.index(score) + 1 for score in scores]


def aim_change(
    before: float, now: float, aim: str, target: float | None, percentage: bool
) -> float | None:
    """Positive when the figure moved the right way."""
    if aim == "lower":
        gain, base = before - now, abs(before)
    elif aim == "higher":
        gain, base = now - before, abs(before)
    elif aim == "target" and target is not None:
        base = abs(before - target)
        gain = base - abs(now - target)
    else:
        return None
    if percentage or gain == 0:
        return gain
    return gain / base if base else None


def compare(row: dict, earlier: dict | None, prefix: str, **aim) -> dict:
    fields = COMPARED | {name: name for name in POSITIONS}
    if earlier is None:
        return {
            f"{prefix}_year": "",
            f"{prefix}_value": None,
            f"{prefix}_aim_change": None,
            **{f"{prefix}_{name}_change": None for name in fields},
        }
    result = {
        f"{prefix}_year": earlier["year"],
        f"{prefix}_value": earlier["value"],
        f"{prefix}_aim_change": aim_change(earlier["value"], row["value"], **aim),
    }
    for name, field in fields.items():
        now, before = row[field], earlier[field]
        if now is None or before is None:
            change = None
        else:
            change = before - now if name in POSITIONS else now - before
        result[f"{prefix}_{name}_change"] = change
    return result


def average(rows: list[dict], published: float | None) -> dict:
    result = {"councils": len(rows), "published": published}
    for name, field in COMPARED.items():
        numbers = [row[field] for row in rows if row[field] is not None]
        result[f"{name}_mean"] = fmean(numbers) if numbers else None
        result[f"{name}_median"] = median(numbers) if numbers else None
    pairs = [(row["scaled_numerator"], row["scaled_denominator"]) for row in rows]
    pairs = [pair for pair in pairs if None not in pair]
    total = sum(denominator for _, denominator in pairs)
    result["ratio"] = sum(numerator for numerator, _ in pairs) / total if total else None
    return result


def calculate(rows: list[dict], indicator) -> tuple[list[dict], list[dict]]:
    """Return (results, averages) for one indicator and price basis.

    Rows need local_authority, year, family_group, value, numerator, denominator,
    scotland_value and family_value. Rows without a value are left out. `indicator`
    supplies the properties.
    """
    aim = {"aim": indicator.aim, "target": indicator.target}
    percentage = indicator.measure_type.strip().casefold() == "percentage"
    scale = {
        "numerator": indicator.numerator_multiplier,
        "denominator": indicator.denominator_multiplier,
    }
    years, councils, averages = defaultdict(list), defaultdict(list), []
    for source in rows:
        if source["value"] is None:
            continue
        row = dict(source)
        for name, multiplier in scale.items():
            number = row[name]
            if number is not None and multiplier is not None:
                number *= multiplier
            row[f"scaled_{name}"] = number
        years[row["year"]].append(row)
        councils[row["local_authority"]].append(row)

    for year, members in years.items():
        groups = defaultdict(list)
        for row in members:
            groups[row["family_group"]].append(row)
        for kind, name, group in [
            ("scot", SCOTLAND, members),
            *(("family", name, group) for name, group in groups.items()),
        ]:
            for row, rank in zip(group, ranks(group, **aim), strict=True):
                row[f"{kind}_rank"] = rank
                row[f"{kind}_pct"] = None if rank is None else rank / len(group)
                row[f"{kind}_count"] = len(group)
            if name:
                field = "scotland_value" if kind == "scot" else "family_value"
                averages.append({"year": year, "group": name, **average(group, group[0][field])})

    results = []
    for history in councils.values():
        history.sort(key=lambda row: row["year"])
        for position, row in enumerate(history):
            previous, first = (history[position - 1], history[0]) if position else (None, None)
            results.append(
                {
                    **row,
                    "is_latest": position == len(history) - 1,
                    **compare(row, previous, "previous", **aim, percentage=percentage),
                    **compare(row, first, "first", **aim, percentage=percentage),
                }
            )
    return results, averages
