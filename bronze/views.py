import gzip
from pathlib import PurePosixPath
from urllib.parse import urlsplit

from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache

from .models import Snapshot
from .sources import SOURCES


@never_cache
def snapshot(request, pk):
    item = get_object_or_404(Snapshot, pk=pk)
    page = Paginator(item.rows.all(), 100)
    page.count = item.row_count  # already known, so skip counting the rows
    titles = {source.key: source.title for source in SOURCES}
    return render(
        request,
        "bronze/snapshot.html",
        {
            "snapshot": item,
            "title": titles.get(item.source, item.source),
            "page": page.get_page(request.GET.get("page")),
        },
    )


def original(request, pk):
    item = get_object_or_404(Snapshot.objects.select_related("original"), pk=pk)
    name = PurePosixPath(urlsplit(item.url).path)
    filename = f"{name.stem}_{item.ingested_at:%Y%m%dT%H%M%SZ}{name.suffix}"
    return HttpResponse(
        gzip.decompress(item.original.content),
        content_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
