import json
import re
from itertools import islice

from django.db import transaction
from django.db.models import Prefetch
from django.http import HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import content_disposition_header
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from reports.designs import rename_notebook
from reports.models import Design
from reports.starter import ready_flow, ready_settings

from .blocks import BLOCKS, DEFAULTS
from .flow import FlowError, blank, check, clean
from .formula import FUNCTION_GROUPS, HELP
from .ipynb import to_ipynb
from .models import Dataset, Notebook, Run
from .recipes import recipes
from .runner import councils, known_for, queue

PAGE_ROWS = 100


def own_notebooks(request):
    return Notebook.objects.filter(owner=request.user)


def own_datasets(request):
    return Dataset.objects.filter(notebook__owner=request.user).select_related("notebook")


def clean_name(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()[:100]


def blocks_for_page() -> dict:
    """The blocks the editor offers, with their forms."""
    return {
        kind: {key: spec[key] for key in ("group", "label", "help", "inputs", "outputs", "fields")}
        | {"input_names": spec.get("input_names", []), "defaults": DEFAULTS.get(kind, {})}
        for kind, spec in BLOCKS.items()
    }


def starting_flow() -> dict:
    read, save = blank("read", "b1", 40, 60), blank("save", "b2", 420, 60)
    save["settings"]["name"] = "My dataset"
    return {
        "version": 1,
        "blocks": [read, save],
        "lines": [{"from": "b1", "port": "out", "to": "b2", "input": 0}],
    }


@never_cache
@require_http_methods(["GET", "POST"])
def notebook_list(request):
    """My datasets: flows, and the notebooks from before them."""
    if request.method == "POST":
        name = clean_name(request.POST.get("name", "")) or "Untitled"
        flow = starting_flow()
        start = request.POST.get("start", "")
        council = request.user.council or next(iter(councils()), "")
        if start == "ready":
            flow = ready_flow(council) if council else flow
        elif council and start in (made := recipes(council)):
            label, _, flow = made[start]
            name = clean_name(request.POST.get("name", "")) or label
        notebook = Notebook.objects.create(
            owner=request.user, name=free_name(request, name), cells=[], flow=flow
        )
        return redirect("notebook", pk=notebook.pk)
    notebooks = own_notebooks(request).prefetch_related(
        Prefetch("datasets", Dataset.objects.defer("content")),
        Prefetch("runs", Run.objects.filter(upto="").defer("cells", "outputs", "flow")),
    )
    return render(
        request,
        "gold/notebook_list.html",
        {
            "recipes": [
                (key, label, about)
                for key, (label, about, _) in recipes(
                    request.user.council or next(iter(councils()), "your council")
                ).items()
            ],
            "flows": [item for item in notebooks if item.is_flow],
            "notebooks": [item for item in notebooks if not item.is_flow],
        },
    )


def free_name(request, name: str, notebook=None) -> str:
    """The name, with a number if another flow has it: reports find datasets by name."""
    others = own_notebooks(request).exclude(pk=notebook.pk if notebook else None)
    taken, wanted, number = set(others.values_list("name", flat=True)), name, 1
    while name in taken:
        number += 1
        name = f"{wanted[:94]} {number}"
    return name


def page_state(notebook) -> dict:
    """What the editor needs to show a flow's checks and its last run."""
    known = known_for(notebook.owner, notebook)
    checked = check(notebook.flow, known)
    run = notebook.runs.defer("cells").first()
    full = notebook.runs.filter(upto="").defer("cells", "outputs").first()
    blocks = {}
    for block_id, info in checked.items():
        result = run.outputs.get(block_id, {}) if run and run.flow == notebook.flow else {}
        rows = {port: table.get("rows_total") for port, table in result.get("outputs", {}).items()}
        blocks[block_id] = info | {
            "rows": rows,
            "run_error": result.get("error", ""),
            "warning": result.get("warning", ""),
        }
    return {
        "blocks": blocks,
        "run": {
            "active": bool(run and run.active),
            "state": run.state if run else "",
            "label": run.get_state_display() if run else "",
            "error": run.error if run else "",
            "upto": run.upto if run else "",
            "current": bool(run and run.flow == notebook.flow),
            "finished": run.finished_at.isoformat() if run and run.finished_at else "",
            "saved": bool(full and full.state == Run.State.DONE),
        },
        "datasets": [
            {
                "name": item.name,
                "rows": item.row_count,
                "url": reverse("dataset", args=[item.pk]),
            }
            for item in notebook.datasets.defer("content")
        ],
        "version": notebook.updated_at.isoformat(),
    }


@never_cache
@require_GET
def notebook_page(request, pk):
    notebook = get_object_or_404(own_notebooks(request), pk=pk)
    if not notebook.is_flow:
        return old_notebook(request, notebook)
    known = known_for(request.user, notebook)
    data = {
        "name": notebook.name,
        "keep_updated": notebook.keep_updated,
        "flow": notebook.flow,
        "blocks": blocks_for_page(),
        "datasets": sorted(known["datasets"]),
        "councils": known["councils"],
        "areas": known["areas"],
        "sources": [[key, item["title"]] for key, item in known["sources"].items()],
        "functions": HELP,
        "function_groups": FUNCTION_GROUPS,
        "state": page_state(notebook),
    }
    return render(request, "gold/flow.html", {"notebook": notebook, "data": data})


def old_notebook(request, notebook):
    return render(
        request,
        "gold/notebook.html",
        {
            "notebook": notebook,
            "cells": notebook.cells,
            "datasets": notebook.datasets.defer("content"),
            "ready": bool(ready_settings(notebook)),
        },
    )


@require_POST
def notebook_save(request, pk):
    """Save the flow and return its checks. Sent by the editor after each change."""
    notebook = get_object_or_404(own_notebooks(request), pk=pk, flow__isnull=False)
    try:
        sent = json.loads(request.body)
        if not isinstance(sent, dict):
            raise FlowError("The page didn't send the flow properly.")
        flow = clean(sent.get("flow"))
    except (ValueError, FlowError) as problem:
        message = (
            str(problem)
            if isinstance(problem, FlowError)
            else "The page didn't send the flow properly."
        )
        return JsonResponse({"error": message}, status=400)
    if sent.get("version") != notebook.updated_at.isoformat():
        problem = "This flow was changed in another window. Reload to get that version."
        return JsonResponse({"error": problem}, status=409)
    before = notebook.name
    name = clean_name(str(sent.get("name") or "")) or before
    notebook.name = free_name(request, name, notebook)
    notebook.keep_updated = sent.get("keep_updated") is not False
    notebook.flow = flow
    with transaction.atomic():
        notebook.save()
        if notebook.name != before:
            rename_notebook(Design.objects.filter(owner=request.user), before, notebook.name)
    if sent.get("run"):
        upto = str(sent.get("upto") or "")
        if upto and upto not in {block["id"] for block in flow["blocks"]}:
            upto = ""
        queue(notebook, upto=upto)
    return JsonResponse({"name": notebook.name} | page_state(notebook))


@never_cache
@require_GET
def notebook_status(request, pk):
    notebook = get_object_or_404(own_notebooks(request), pk=pk)
    if not notebook.is_flow:
        return JsonResponse({"run": {"active": False}})
    return JsonResponse(page_state(notebook))


@never_cache
@require_GET
def block_result(request, pk, block):
    """A block's rows from the last run, if the flow hasn't changed since."""
    notebook = get_object_or_404(own_notebooks(request), pk=pk, flow__isnull=False)
    run = notebook.runs.first()
    if run is None or run.flow != notebook.flow or block not in run.outputs:
        return JsonResponse({"missing": True})
    return JsonResponse(run.outputs[block])


@require_POST
def notebook_run(request, pk):
    notebook = get_object_or_404(own_notebooks(request), pk=pk, flow__isnull=False)
    queue(notebook)
    if request.POST.get("next") == "list":
        return redirect("notebooks")
    return redirect("notebook", pk=pk)


@require_POST
def notebook_stop(request, pk):
    notebook = get_object_or_404(own_notebooks(request), pk=pk)
    notebook.runs.filter(state__in=[Run.State.QUEUED, Run.State.RUNNING]).update(
        state=Run.State.STOPPED
    )
    if request.headers.get("Accept") == "application/json":
        return JsonResponse({"stopped": True})
    return redirect("notebook", pk=pk)


@require_POST
def notebook_delete(request, pk):
    get_object_or_404(own_notebooks(request), pk=pk).delete()
    return redirect("notebooks")


@require_POST
def notebook_rebuild(request, pk):
    """Turn an old notebook into a flow. Its datasets stay until the flow first runs."""
    notebook = get_object_or_404(own_notebooks(request), pk=pk, flow__isnull=True)
    found = ready_settings(notebook)
    if found:
        notebook.flow = ready_flow(**found)
    else:
        flow = {"version": 1, "blocks": [blank("read", "b1", 40, 60)], "lines": []}
        for number, dataset in enumerate(notebook.datasets.defer("content"), 2):
            save = blank("save", f"b{number}", 420, 60 + (number - 2) * 110)
            save["settings"]["name"] = dataset.name
            flow["blocks"].append(save)
        notebook.flow = flow
    notebook.save()
    if found:
        queue(notebook)
    return redirect("notebook", pk=pk)


def download(content, name: str, kind: str):
    response = (HttpResponse if isinstance(content, str) else StreamingHttpResponse)(
        content, content_type=kind
    )
    response["Content-Disposition"] = content_disposition_header(True, name)
    return response


@require_GET
def notebook_file(request, pk):
    notebook = get_object_or_404(own_notebooks(request), pk=pk)
    if notebook.is_flow:
        content = json.dumps(notebook.flow, indent=1)
        return download(content, f"{notebook.name}.json", "application/json")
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
            "described": any(column.get("description") for column in dataset.columns),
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
