"""Where other sources disagree with an LGBF figure: notes to show beside it, never a change to it.

Two checks record differences: `rebuilds.py` (other sources, in `SourceCheck`) and `cost_checks.py`
(council spending, in `CostCheck`). This reads both, for one indicator.
"""

from collections import defaultdict

from bronze.public import SOURCES

from .models import CostCheck, SourceCheck
from .rebuilds import CHECKS

FIELDS = {"value": "figure", "numerator": "numerator", "denominator": "denominator"}


def number(figure) -> str:
    return f"{figure:,.6g}" if abs(figure) < 1e6 else f"{figure:,.0f}"


def because(name: str, explained) -> str:
    """Why, where the publisher's corrections account for it exactly (`rebuilds.explain`)."""
    if not explained:
        return ""
    if explained[0].get("version"):
        item = explained[0]
        return (
            f" {item['field']} ({number(item['old'])}) gives the LGBF's figure exactly; {name}'s "
            f"newest is {number(item['new'])}, which the LGBF hasn't taken in."
        )
    parts = [
        f"{item['field']} from {number(item['old'])} to {number(item['new'])}"
        + (f" on {when(item['on'])}" if item.get("on") else "")
        for item in explained
    ]
    return (
        f" {name} corrected {'; and '.join(parts)}. With the old "
        f"figure{'s' if len(parts) > 1 else ''}, the LGBF's is matched exactly: it was published "
        "before the correction."
    )


def when(day: str) -> str:
    from datetime import date

    try:
        found = date.fromisoformat(day[:10])
    except ValueError:
        return day
    return f"{found.day} {found:%B %Y}"


def notes(code: str) -> dict[tuple[str, str], list[str]]:
    """{(council, LGBF year): [note]} for one indicator."""
    return every_note().get(code, {})


def every_note() -> dict[str, dict[tuple[str, str], list[str]]]:
    """{indicator: {(council, LGBF year): [note]}}."""
    found: dict[str, dict] = defaultdict(lambda: defaultdict(list))
    # Older records don't say which figure was checked.
    checked = {(source, r.indicator): r.field for source, items in CHECKS.items() for r in items}
    for check in SourceCheck.objects.all():
        name = SOURCES.get(check.source, check.source)
        for item in check.differences:
            code = item.get("indicator", "")
            field = item.get("field") or checked.get((check.source, code), "value")
            what = FIELDS.get(field, "figure")
            found[code][item["council"], item["year"]].append(
                f"{name}'s figures give a {what} of {number(item['source'])}; "
                f"the LGBF's is {number(item['lgbf'])}.{because(name, item.get('explained'))}"
            )
    costs = CostCheck.objects.first()
    for item in costs.differences if costs else []:
        found[item.get("code", "")][item["council"], item["year"]].append(
            f"The council's spending returns add up to £{number(item['rebuilt'])} thousand; "
            f"the LGBF's cost is £{number(item['published'])} thousand."
        )
    return found
