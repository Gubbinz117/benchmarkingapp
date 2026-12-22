import gzip
import os
from pathlib import PurePosixPath

from django.conf import settings
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.csp import CSP
from django.views.decorators.cache import never_cache
from django.views.decorators.clickjacking import xframe_options_deny
from django.views.decorators.csp import csp_override
from django.views.decorators.http import require_http_methods

from accounts.access import admin_required

from . import removal
from .lfr import file_name
from .models import RemovedService, Snapshot
from .sources import SOURCES


@never_cache
def snapshot(request, pk):
    item = get_object_or_404(Snapshot, pk=pk)
    if not item.row_count:  # a workbook or document saved whole
        return redirect("original", pk=pk)
    page = Paginator(range(item.row_count), 100).get_page(request.GET.get("page"))
    numbers = page.object_list
    titles = {source.key: source.title for source in SOURCES}
    return render(
        request,
        "bronze/snapshot.html",
        {
            "snapshot": item,
            "title": titles.get(item.source, item.source),
            "page": page,
            "rows": item.cells(numbers.start, numbers.stop),
        },
    )


@csp_override({**settings.SECURE_CSP, "object-src": [CSP.SELF]})  # the browser's PDF viewer
@xframe_options_deny
def document(request, pk):
    """A saved PDF, opened in the browser so a link can go to its page."""
    item = get_object_or_404(Snapshot.objects.select_related("original"), pk=pk, encoding="pdf")
    return HttpResponse(
        gzip.decompress(item.original.content),
        content_type="application/pdf",
        headers={"Content-Disposition": "inline", "X-Content-Type-Options": "nosniff"},
    )


def original(request, pk):
    item = get_object_or_404(Snapshot.objects.select_related("original"), pk=pk)
    name = PurePosixPath(file_name(item.url).replace('"', ""))
    filename = f"{name.stem}_{item.ingested_at:%Y%m%dT%H%M%SZ}{name.suffix}"
    return HttpResponse(
        gzip.decompress(item.original.content),
        content_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@never_cache
@admin_required
@require_http_methods(["GET", "POST"])
def removals(request):
    """Removing a care service's personal details (removal.py). Shows what's held, then puts
    the service on the removal list; the scheduler blanks the saved files within a minute."""
    problem, query = "", request.GET.get("q", "").strip()
    if request.method == "POST":
        try:
            removal.ask(
                request.POST.get("number", ""), request.POST.get("name_too") == "on", request.user
            )
        except removal.RemovalError as error:
            problem = str(error)
        else:
            return redirect("removals")
    return render(
        request,
        "bronze/removals.html",
        {
            "query": query,
            "found": removal.find(query) if query else [],
            "problem": problem,
            "removed": RemovedService.objects.select_related("removed_by")[:200],
            "nightly": int(os.environ.get("BACKUP_DAILY_KEEP") or 14),
        },
    )
