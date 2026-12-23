from django import template

from silver.formats import format_number

register = template.Library()
register.filter("as_format", format_number)


@register.simple_tag
def change(indicator, result, since):
    """The change since the previous or first year, e.g. "-3.2%" or "1.4 pp"."""
    difference = getattr(result, f"{since}_value_change")
    before = getattr(result, f"{since}_value")
    if difference is None:
        return ""
    if "pp" in indicator.change_format or indicator.measure_type.casefold() == "percentage":
        scale = 100 if indicator.measure_type.casefold() == "percentage" else 1
        text = format_number(difference * scale, '0.0 "pp"')
    elif before:
        text = format_number(difference / abs(before), "0.0%")
    else:
        text = format_number(difference, indicator.number_format)
    return f"+{text}" if difference > 0 else text


@register.simple_tag
def direction(result, since):
    gain = getattr(result, f"{since}_aim_change")
    if gain is None:
        return ""
    return "Better" if gain > 0 else "Worse" if gain < 0 else "Same"


@register.filter
def period(row) -> str:
    """The period a figure really covers, such as 2024 or March 2025 (periods.py)."""
    from silver.periods import shown

    found = getattr(row, "period", "") or ""
    return shown(found, getattr(row, "period_kind", "")) if found else getattr(row, "year", "")


@register.filter
def period_note(row) -> str:
    """Beside a period: the LGBF's label where it differs, or that the period isn't confirmed."""
    year, found = getattr(row, "year", ""), getattr(row, "period", "") or ""
    if not getattr(row, "period_basis", ""):
        return f"LGBF {year}, period not confirmed" if year else ""
    return f"LGBF {year}" if found and found != year else ""


@register.filter
def get(mapping, key):
    """`mapping|get:key`: a dictionary's entry, or nothing."""
    return mapping.get(key) if hasattr(mapping, "get") else None


@register.filter
def figure(value, unit="") -> str:
    """A source figure on the Detail tab, by `detail.unit_of`."""
    if value is None:
        return ""
    if unit == "share":
        return f"{value * 100:.1f}%"
    if unit == "percent":
        return f"{value:.1f}%"
    text = f"{value:,.0f}" if abs(value) >= 100 else f"{value:,.2f}".rstrip("0").rstrip(".")
    return f"£{text}" if unit == "pounds" else text


@register.filter
def plain_words(indicator):
    """What an indicator is, in the publisher's own words (silver/plain.py)."""
    from silver.plain import plain

    return plain(getattr(indicator, "description", ""), getattr(indicator, "title", ""))
