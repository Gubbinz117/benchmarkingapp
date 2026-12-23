"""Revisions (user's pick): every figure a newer version of a source's file changed, by table
and council, newest first. Found by datasets.py as tables are rebuilt; the LGBF's own amended
figures are on each indicator's page (amendments.py)."""

from django.core.paginator import Paginator
from django.db.models import Count
from django.shortcuts import render
from django.views.decorators.cache import never_cache

from .models import SourceRevision, SourceTable
from .templatetags.indicators import figure

PAGE = 200


@never_cache
def revisions(request):
    tables = {
        t.key: t
        for t in SourceTable.objects.filter(revisions__isnull=False).annotate(
            revised=Count("revisions")
        )
    }
    chosen = request.GET.get("table", "")
    chosen = chosen if chosen in tables else ""
    council = request.GET.get("council", "")
    rows = SourceRevision.objects.select_related("table")
    if chosen:
        rows = rows.filter(table__key=chosen)
    councils = sorted(set(rows.values_list("area", flat=True)))
    council = council if council in councils else ""
    if council:
        rows = rows.filter(area=council)
    page = Paginator(rows, PAGE).get_page(request.GET.get("page"))
    found = []
    for item in page:
        measure = item.table.measures.get(item.measure, {})
        unit = measure.get("unit", "")
        found.append({
            "table": item.table, "area": item.area, "period": item.period,
            "measure": measure.get("title", item.measure),
            "dims": ", ".join(str(v) for v in item.dims.values()),
            "before": figure(item.before, unit),
            "after": figure(item.after, unit) if item.after is not None else "taken away",
            "found_at": item.found_at,
        })  # fmt: skip
    query = request.GET.copy()
    query.pop("page", None)
    return render(
        request,
        "silver/revisions.html",
        {
            "tables": sorted(tables.values(), key=lambda t: t.title),
            "chosen": chosen,
            "councils": councils,
            "council": council,
            "rows": found,
            "page": page,
            "query": query.urlencode(),
        },
    )
