from django import template

from silver.formats import format_number

register = template.Library()
register.filter("as_format", format_number)


@register.filter
def amended_from(amendment):
    """The figure an amendment replaced."""
    return amendment["changes"]["amount"]["from"]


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
