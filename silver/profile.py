"""A council's profile (user's picks, 2026-12-23): its gap to the median, the direction of its
figures over three years, and figures unusually far from the rest. No Django: plain numbers.

Better and worse come only from an indicator's own aim ("higher" or "lower"); figures without
one, such as most source tables, get a direction but no judgement. Medians are ours, as
everywhere (user's choice).
"""

from statistics import median

FLAT = 0.02  # a change under 2% (or 0.5 points for percentages) over three years is flat
FLAT_POINTS = 0.5
YEARS = 3
UNUSUAL = 3.5  # robust z-score: this many scaled median absolute deviations from the median


def judged(change: float, aim: str) -> str:
    """'better', 'worse' or '' for a change, by the figure's aim."""
    if not change or aim not in ("higher", "lower"):
        return ""
    return "better" if (change > 0) == (aim == "higher") else "worse"


def trend(values: list[tuple[str, float]], aim: str, points: bool) -> dict | None:
    """The direction over the last three years: values are (year, value), oldest first.
    `points`: percentages, compared as a difference rather than a share."""
    found = [(year, v) for year, v in values if v is not None]
    if len(found) < 2:
        return None
    latest_year, latest = found[-1]
    start_year, start = found[max(0, len(found) - 1 - YEARS)]
    change = latest - start
    if points:
        flat = abs(change) < FLAT_POINTS
    else:
        flat = not start or abs(change / start) < FLAT
    way = "flat" if flat else ("up" if change > 0 else "down")
    return {
        "way": way,
        "judged": "" if flat else judged(change, aim),
        "since": start_year,
        "to": latest_year,
    }


def gap(value: float | None, middle: float | None, aim: str, points: bool) -> dict | None:
    """How far a figure is from a median: as points for percentages, else as a share."""
    if value is None or middle is None:
        return None
    difference = value - middle
    share = None if points or not middle else difference / abs(middle)
    return {
        "difference": difference,
        "share": share,
        "judged": judged(difference, aim),
        "above": difference > 0,
        "size": abs(share if share is not None else difference),
    }


def unusual(value: float | None, others: list[float]) -> bool:
    """Far from every other council's figure: more than UNUSUAL robust deviations from the
    median of all of them. Needs at least eight councils, and some spread."""
    figures = [v for v in others if v is not None]
    if value is None or len(figures) < 8:
        return False
    middle = median(figures)
    spread = median(abs(v - middle) for v in figures) * 1.4826
    if not spread:
        return False
    return abs(value - middle) / spread > UNUSUAL
