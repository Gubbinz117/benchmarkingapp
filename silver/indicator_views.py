from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .calculate import SCOTLAND
from .enrich import digest, save_edit
from .models import Indicator, IndicatorAverage, IndicatorEdit, IndicatorValue
from .properties import (
    AIM,
    INFO,
    LOCAL,
    LONG,
    METADATA,
    NUMBER,
    SECTIONS,
    SUGGEST,
    defaults,
    read_property,
)

BASES = {"real": "Real terms", "cash": "Cash"}
ORIGINS = {INFO: "Spatial Hub", METADATA: "Spatial Hub", LOCAL: ""}


@never_cache
def indicator_list(request):
    everything = list(Indicator.objects.all())
    query = request.GET.get("q", "").strip()
    area = request.GET.get("area", "")
    show = request.GET.get("show", "")
    found = [
        item
        for item in everything
        if (
            not query or query.casefold() in f"{item.code} {item.sort_code} {item.title}".casefold()
        )
        and (not area or item.service_area == area)
        and (show != "edited" or item.edited)
        and (show != "problem" or item.problem)
    ]
    return render(
        request,
        "silver/indicator_list.html",
        {
            "indicators": found,
            "total": len(everything),
            "areas": sorted({item.service_area for item in everything if item.service_area}),
            "query": query,
            "area": area,
            "show": show,
        },
    )


@never_cache
def indicator_results(request, code):
    indicator = get_object_or_404(Indicator, code=code)
    basis = request.GET.get("basis")
    basis = basis if basis in BASES else "real"
    results = IndicatorValue.objects.filter(code=code, price_basis=basis).exclude(value=None)
    years = sorted(results.values_list("year", flat=True).distinct(), reverse=True)
    year = request.GET.get("year")
    year = year if year in years else (years[0] if years else "")
    rows = sorted(
        results.filter(year=year),
        key=lambda row: (row.scot_rank is None, row.scot_rank, row.local_authority),
    )
    averages = list(IndicatorAverage.objects.filter(code=code, price_basis=basis, year=year))
    averages.sort(key=lambda row: (row.group != SCOTLAND, row.group))
    return render(
        request,
        "silver/indicator_results.html",
        {
            "indicator": indicator,
            "bases": BASES.items(),
            "basis": basis,
            "years": years,
            "year": year,
            "rows": rows,
            "averages": averages,
        },
    )


def as_text(value) -> str:
    if value is None:
        return ""
    return f"{value:.12g}" if isinstance(value, float) else str(value)


@never_cache
@require_http_methods(["GET", "POST"])
def indicator_properties(request, code):
    indicator = Indicator.objects.filter(code=code).first()
    if indicator is None:
        raise Http404
    start = defaults(code)
    edit = IndicatorEdit.objects.filter(code=code).first()
    edited = edit.values if edit else {}
    # Saving compares the form with the source, so both must be the same version.
    version = digest([start, edited])
    errors = {}

    if request.method == "POST":
        if "reset" in request.POST:
            save_edit(code, {})
            return redirect("indicator-properties", code=code)
        if request.POST.get("form_version") != version:
            errors[""] = "This indicator changed while the page was open. Reload it and try again."
        else:
            values = {}
            for section in SECTIONS.values():
                for item in section:
                    text = request.POST.get(item.name)
                    if text is None:
                        errors[item.name] = "is missing from the form."
                        continue
                    if text == as_text(start[item.name]):
                        continue  # same as the source, so keep following it
                    try:
                        value = read_property(item, text)
                    except ValueError as error:
                        errors[item.name] = str(error)
                        continue
                    if value != start[item.name]:
                        values[item.name] = value
            if not errors and values.get("aim", start["aim"]) == "target":
                if values.get("target", start["target"]) is None:
                    errors["target"] = "enter a target, or choose another aim."
            if not errors:
                save_edit(code, values)
                return redirect("indicator-properties", code=code)

    everyone = list(Indicator.objects.all())
    sections = []
    for title, items in SECTIONS.items():
        fields = []
        for item in items:
            current = as_text({**start, **edited}[item.name])
            default = as_text(start[item.name])
            fields.append(
                {
                    "item": item,
                    "value": request.POST.get(item.name, current) if errors else current,
                    "default": default,
                    "default_label": Indicator.AIMS.get(default, default)
                    if item.kind == AIM
                    else default,
                    "edited": item.name in edited,
                    "origin": ORIGINS.get(item.origin, "Worked out from the data"),
                    "error": errors.get(item.name, ""),
                    "long": item.kind == LONG,
                    "aim": item.kind == AIM,
                    "number": item.kind == NUMBER,
                    "suggestions": sorted({getattr(i, item.name) for i in everyone} - {""})
                    if item.kind == SUGGEST
                    else None,
                }
            )
        sections.append({"title": title, "fields": fields})
    return render(
        request,
        "silver/indicator_properties.html",
        {
            "indicator": indicator,
            "sections": sections,
            "aims": Indicator.AIMS.items(),
            "form_version": version,
            "edit": edit,
            "errors": errors,
            "general_error": errors.get("", ""),
        },
        status=400 if errors else 200,
    )
