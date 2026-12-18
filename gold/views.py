import re
from itertools import islice

from django.db import transaction
from django.db.models import Prefetch
from django.http import HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import content_disposition_header
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from reports.designs import rename_notebook
from reports.models import Design
from silver.models import Expenditure, Indicator, IndicatorAverage, IndicatorValue

from . import starter
from .ipynb import check_cells, from_ipynb, to_ipynb
from .models import Dataset, Notebook, Run
from .runner import queue, table_columns

PAGE_ROWS = 100
MAX_UPLOAD = 5_000_000
TABLES = {
    "indicator_values": IndicatorValue,
    "indicators": Indicator,
    "averages": IndicatorAverage,
    "expenditure": Expenditure,
}


def own_notebooks(request):
    return Notebook.objects.filter(owner=request.user)


def own_datasets(request):
    return Dataset.objects.filter(notebook__owner=request.user).select_related("notebook")


def clean_name(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()[:100]


@never_cache
@require_http_methods(["GET", "POST"])
def notebook_list(request):
    error = ""
    if request.method == "POST":
        name, cells = clean_name(request.POST.get("name", "")), starter.CELLS
        if upload := request.FILES.get("file"):
            name = name or clean_name(upload.name.removesuffix(".ipynb"))
            try:
                if upload.size > MAX_UPLOAD:
                    raise ValueError("That file is too big. Clear its outputs and try again.")
                cells = from_ipynb(upload.read())
            except ValueError as problem:
                error = str(problem)
        if not error:
            notebook = Notebook.objects.create(
                owner=request.user, name=free_name(request, name or "Untitled"), cells=cells
            )
            return redirect("notebook", pk=notebook.pk)
    notebooks = own_notebooks(request).prefetch_related(
        Prefetch("datasets", Dataset.objects.defer("content")),
        Prefetch("runs", Run.objects.defer("cells", "outputs")),
    )
    return render(
        request,
        "gold/notebook_list.html",
        {"notebooks": notebooks, "error": error},
        status=400 if error else 200,
    )


def free_name(request, name: str, notebook=None) -> str:
    """The name, with a number if another notebook has it: reports find datasets by name."""
    others = own_notebooks(request).exclude(pk=notebook.pk if notebook else None)
    taken, wanted, number = set(others.values_list("name", flat=True)), name, 1
    while name in taken:
        number += 1
        name = f"{wanted[:94]} {number}"
    return name


def read_cells(post) -> list[dict]:
    kinds, sources = post.getlist("kind"), post.getlist("source")
    if len(kinds) != len(sources) or set(kinds) - {"code", "text"}:
        raise ValueError("The page didn't send the notebook properly. Reload it and try again.")
    return check_cells(
        [
            {"kind": kind, "source": source.replace("\r\n", "\n")}
            for kind, source in zip(kinds, sources, strict=True)
        ]
    )


@never_cache
@require_http_methods(["GET", "POST"])
def notebook_page(request, pk):
    notebook = get_object_or_404(own_notebooks(request), pk=pk)
    cells, error = notebook.cells, ""
    if request.method == "POST":
        before = notebook.name
        name = clean_name(request.POST.get("name", "")) or before
        notebook.name = free_name(request, name, notebook)
        notebook.keep_updated = "keep_updated" in request.POST
        try:
            notebook.cells = cells = read_cells(request.POST)
        except ValueError as problem:
            error = str(problem)
        else:
            with transaction.atomic():
                notebook.save()
                if notebook.name != before:
                    designs = Design.objects.filter(owner=request.user)
                    rename_notebook(designs, before, notebook.name)
            if "run" in request.POST:
                queue(notebook)
            return redirect("notebook", pk=pk)
    run = notebook.runs.first()
    shown = []
    for number, cell in enumerate(cells):
        # Only show a result next to the code that made it.
        same = run and number < len(run.cells) and run.cells[number] == cell
        shown.append({**cell, "output": run.outputs.get(str(number)) if same else None})
    tables = [{"name": name, "columns": table_columns(model)} for name, model in TABLES.items()]
    return render(
        request,
        "gold/notebook.html",
        {
            "notebook": notebook,
            "cells": shown,
            "run": run,
            "changed": run and run.cells != cells,
            "datasets": notebook.datasets.defer("content"),
            "tables": tables,
            "blank_code": {"kind": "code", "source": ""},
            "blank_text": {"kind": "text", "source": ""},
            "error": error,
        },
        status=400 if error else 200,
    )


@never_cache
@require_GET
def notebook_status(request, pk):
    run = get_object_or_404(own_notebooks(request), pk=pk).runs.defer("cells", "outputs").first()
    return JsonResponse({"active": bool(run and run.active), "state": run.state if run else ""})


@require_POST
def notebook_run(request, pk):
    queue(get_object_or_404(own_notebooks(request), pk=pk))
    return redirect("notebook", pk=pk)


@require_POST
def notebook_stop(request, pk):
    notebook = get_object_or_404(own_notebooks(request), pk=pk)
    notebook.runs.filter(state__in=[Run.State.QUEUED, Run.State.RUNNING]).update(
        state=Run.State.STOPPED
    )
    return redirect("notebook", pk=pk)


@require_POST
def notebook_delete(request, pk):
    get_object_or_404(own_notebooks(request), pk=pk).delete()
    return redirect("notebooks")


def download(content, name: str, kind: str):
    response = (HttpResponse if isinstance(content, str) else StreamingHttpResponse)(
        content, content_type=kind
    )
    response["Content-Disposition"] = content_disposition_header(True, name)
    return response


@require_GET
def notebook_file(request, pk):
    notebook = get_object_or_404(own_notebooks(request), pk=pk)
    return download(to_ipynb(notebook.cells), f"{notebook.name}.ipynb", "application/x-ipynb+json")


@never_cache
@require_GET
def dataset_page(request, pk):
    dataset = get_object_or_404(own_datasets(request), pk=pk)
    pages = max(1, -(-dataset.row_count // PAGE_ROWS))
    wanted = request.GET.get("page", "1")
    page = min(max(int(wanted), 1), pages) if wanted.isascii() and wanted.isdecimal() else 1
    start = (page - 1) * PAGE_ROWS
    rows = [
        list(zip(dataset.columns, row, strict=False))
        for row in islice(dataset.rows(), start, start + PAGE_ROWS)
    ]
    return render(
        request,
        "gold/dataset.html",
        {
            "dataset": dataset,
            "rows": rows,
            "page": page,
            "pages": pages,
            "previous": page - 1,
            "next": page + 1 if page < pages else 0,
        },
    )


@require_GET
def dataset_file(request, pk):
    dataset = get_object_or_404(own_datasets(request), pk=pk)
    # The mark at the start tells Excel the file is UTF-8, so that £ and é come out right.
    return download(dataset.csv_parts(b"\xef\xbb\xbf"), f"{dataset.name}.csv", "text/csv")
