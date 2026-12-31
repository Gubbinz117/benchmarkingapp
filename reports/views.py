import json
import re

from django.db import transaction
from django.db.models import Max, Prefetch
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import content_disposition_header
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from gold.models import Dataset
from silver import layer

from . import starter
from .designs import (
    DesignError,
    clean_body,
    clean_theme,
    code,
    number,
    rename_snippet,
    source_name,
)
from .export import queue
from .models import Design, Export, Image, Report
from .pictures import NAMES as PICTURES
from .pictures import THEMES
from .render import RenderError, document
from .render import render as render_designs

MAX_IMAGE, MAX_CODE, MAX_CHOICES = 2_000_000, 200_000, 300
IMAGE_KINDS = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF8", "image/gif"),
)


def own(request, model):
    return model.objects.filter(owner=request.user)


def own_datasets(request):
    datasets = Dataset.objects.filter(notebook__owner=request.user)
    return datasets.select_related("notebook").order_by("notebook__name", "name")


def clean_name(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()[:100]


def snippet_name(request, text: str, design=None) -> str:
    """A name nothing else uses, because templates refer to snippets by name."""
    others = own(request, Design).filter(kind=Design.Kind.SNIPPET)
    if design:
        others = others.exclude(pk=design.pk)
    return starter.free_name(others.values_list("name", flat=True), clean_name(text) or "Snippet")


@never_cache
@require_http_methods(["GET", "POST"])
def report_list(request):
    if request.method == "POST":
        name = clean_name(request.POST.get("name", "")) or "Untitled report"
        if request.POST.get("start") in ("ready", "condensed"):
            layout = "condensed" if request.POST["start"] == "condensed" else "standard"
            council = request.POST.get("council", "")
            report = starter.create_report(request.user, name, council, layout)
        else:
            with transaction.atomic():
                report = Report.objects.create(owner=request.user, name=name)
                for position, (kind, title) in enumerate((("base", "Every page"), ("page", name))):
                    report.designs.create(
                        owner=request.user, kind=kind, name=title, position=position
                    )
        return redirect("report", pk=report.pk)
    values = layer.values(request.user)
    finished = Export.objects.defer("pdf").filter(state=Export.State.DONE)
    return render(
        request,
        "reports/report_list.html",
        {
            "reports": own(request, Report).prefetch_related(
                "designs", Prefetch("exports", finished, to_attr="ready")
            ),
            "snippets": own(request, Design).filter(kind=Design.Kind.SNIPPET).order_by("name"),
            "images": own(request, Image).defer("content"),
            "councils": values.order_by("local_authority")
            .values_list("local_authority", flat=True)
            .distinct(),
            "image_error": request.GET.get("image") == "refused",
            "added": request.GET.get("added") == "snippets",
            "has_data": starter.has_notebook(request.user),
        },
    )


FONT_NAMES = [
    ("", "Open Sans"),
    ("sans", "DejaVu Sans"),
    ("serif", "DejaVu Serif (with serifs)"),
    ("mono", "DejaVu Sans Mono (fixed width)"),
]


def theme_colours(request, design) -> list[str]:
    """The colours offered in the designer: the report's own, or for a snippet all of them."""
    if design.report:
        return clean_theme(design.report.theme)["colours"]
    found = [
        clean_theme(item)["colours"]
        for item in own(request, Report).values_list("theme", flat=True)
    ]
    return list(dict.fromkeys(colour for colours in found for colour in colours))[:12]


def read_values(post) -> dict[str, str]:
    pairs = zip(post.getlist("key"), post.getlist("value"), strict=False)
    keys = ((re.sub(r"\W+", "_", key).strip("_")[:50], value) for key, value in pairs)
    return {key: value[:5000] for key, value in keys if key}


@never_cache
@require_http_methods(["GET", "POST"])
def report_page(request, pk):
    report = get_object_or_404(own(request, Report), pk=pk)
    if request.method == "POST":
        report.name = clean_name(request.POST.get("name", "")) or report.name
        paper = request.POST.get("paper", "")
        report.paper = paper if paper in Report.PAPERS else report.paper
        report.landscape = request.POST.get("landscape") != "no"
        report.css = request.POST.get("css", "").replace("\r\n", "\n")[:MAX_CODE]
        report.values = read_values(request.POST)
        removed = set(request.POST.getlist("remove_colour"))
        colours = [
            item
            for place, item in enumerate(request.POST.getlist("colour"))
            if str(place) not in removed
        ]
        if request.POST.get("add_colour"):
            colours.append(request.POST.get("new_colour", ""))
        report.theme = clean_theme(
            {
                "font": request.POST.get("font", ""),
                "color": request.POST.get("text_color", "")
                if request.POST.get("own_color")
                else "",
                "colours": colours,
            }
        )
        report.save()
        return redirect("report", pk=pk)
    exports = report.exports.defer("pdf")
    return render(
        request,
        "reports/report.html",
        {
            "report": report,
            "base": report.designs.filter(kind=Design.Kind.BASE).first(),
            "pages": report.designs.filter(kind=Design.Kind.PAGE),
            "papers": list(Report.PAPERS),
            "theme": clean_theme(report.theme),
            "fonts": FONT_NAMES,
            "export": exports.first(),
            "ready": exports.filter(state=Export.State.DONE).first(),
        },
    )


@require_POST
def report_change(request, pk):
    """Buttons on the report page that change its pages."""
    report = get_object_or_404(own(request, Report), pk=pk)
    action = request.POST.get("action")
    pages = list(report.designs.filter(kind=Design.Kind.PAGE))
    page = next((item for item in pages if str(item.pk) == request.POST.get("page")), None)
    with transaction.atomic():
        if action == "delete-report":
            report.delete()
            return redirect("reports")
        if action == "copy-report":
            designs = list(report.designs.all())
            report.pk, report.name = None, f"{report.name[:90]} (copy)"
            report._state.adding = True
            report.save()
            for design in designs:
                design.pk, design.report = None, report
            Design.objects.bulk_create(designs)
            return redirect("report", pk=report.pk)
        if action == "add":
            last = report.designs.aggregate(last=Max("position"))["last"] or 0
            page = report.designs.create(
                owner=request.user, kind="page", name="New page", position=last + 1
            )
            return redirect("design", pk=page.pk)
        if page and action == "delete":
            page.delete()
        elif page and action in ("up", "down", "copy"):
            place = pages.index(page)
            if action == "copy":
                copied = Design.objects.get(pk=page.pk)
                copied.pk, copied.name = None, f"{page.name[:90]} (copy)"
                copied._state.adding = True
                copied.save()
                pages.insert(place + 1, copied)
            else:
                pages.insert(max(0, place + (1 if action == "down" else -1)), pages.pop(place))
            for position, item in enumerate(pages, 1):
                Design.objects.filter(pk=item.pk).update(position=position)
    return redirect("report", pk=pk)


@require_POST
def report_export(request, pk):
    queue(get_object_or_404(own(request, Report), pk=pk))
    return redirect("report", pk=pk)


@require_POST
def council_report(request):
    """One click (user's pick): the ready-made report for a council, as a PDF. The same report
    is used again for that council, so it stays as the person left it."""
    council = request.POST.get("council", "")
    if not layer.values(request.user).filter(local_authority=council).exists():
        raise Http404("No such council")
    name = clean_name(f"{council}: benchmarking report")
    report = own(request, Report).filter(name=name).first()
    if report is None:
        report = starter.create_report(request.user, name, council, "condensed")
    queue(report)
    return redirect("report", pk=report.pk)


@never_cache
@require_GET
def report_status(request, pk):
    export = get_object_or_404(own(request, Report), pk=pk).exports.defer("pdf").first()
    return JsonResponse({"active": bool(export and export.active)})


@require_GET
def export_file(request, pk):
    export = get_object_or_404(Export, pk=pk, report__owner=request.user, state=Export.State.DONE)
    response = HttpResponse(export.pdf, content_type="application/pdf")
    response["Content-Disposition"] = content_disposition_header(
        "download" in request.GET, f"{export.report.name}.pdf"
    )
    return response


@require_POST
def snippet_add(request):
    design = Design.objects.create(
        owner=request.user,
        kind=Design.Kind.SNIPPET,
        name=snippet_name(request, request.POST.get("name", "")),
    )
    return redirect("design", pk=design.pk)


@require_POST
def snippet_ready(request):
    """Add the ready-made snippets, such as to a report made before there were this many."""
    starter.ready_snippets(request.user, request.POST.get("council", ""))
    return redirect("/reports/?added=snippets")


@require_POST
def snippet_delete(request, pk):
    get_object_or_404(own(request, Design), pk=pk, kind=Design.Kind.SNIPPET).delete()
    return redirect("reports")


def image_kind(content: bytes) -> str:
    for start, kind in IMAGE_KINDS:
        if content.startswith(start):
            return kind
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    return "image/svg+xml" if b"<svg" in content[:5000].lower() else ""


@require_POST
def image_add(request):
    upload = request.FILES.get("file")
    content = upload.read() if upload and upload.size <= MAX_IMAGE else b""
    image = None
    if kind := image_kind(content):
        name = clean_name(upload.name.rsplit(".", 1)[0]) or "Image"
        image = Image.objects.create(owner=request.user, name=name, kind=kind, content=content)
    if "json" in request.POST:
        if not image:
            problem = "Use a PNG, JPEG, SVG, GIF or WebP image of up to 2 MB."
            return JsonResponse({"error": problem}, status=400)
        return JsonResponse({"id": image.pk, "name": image.name})
    return redirect("reports" if image else "/reports/?image=refused")


@require_GET
def image_file(request, pk):
    image = get_object_or_404(own(request, Image), pk=pk)
    response = HttpResponse(image.content, content_type=image.kind)
    # An SVG can hold scripts. Opened by itself, it must not run them as this site.
    response["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
    return response


@require_POST
def image_delete(request, pk):
    get_object_or_404(own(request, Image), pk=pk).delete()
    return redirect("reports")


# The designer


def names(request) -> dict[int, str]:
    snippets = own(request, Design).filter(kind=Design.Kind.SNIPPET)
    return dict(snippets.values_list("pk", "name"))


def drawn(request, design: Design, show: str) -> dict:
    """The design as it looks now, for the canvas."""
    template, css = code(design, names(request))
    answer = {
        "version": design.version,
        "name": design.name,
        "code": {"html": template, "css": css},
        "html": "",
        "css": [],
        "warnings": [],
        "choices": [],
        "error": "",
    }
    try:
        result = render_designs(request.user, design.report, [design], show=show)
        answer |= {key: result[key] for key in ("html", "css", "warnings", "choices")}
    except RenderError as problem:
        answer["error"] = str(problem)
    return answer


@never_cache
@require_GET
def design_page(request, pk):
    design = get_object_or_404(own(request, Design).select_related("report"), pk=pk)
    width, height = design.size
    data = {
        "kind": design.kind,
        "name": design.name,
        "version": design.version,
        "size": [width, height],
        "body": clean_body(design.body),
        "use_code": design.use_code,
        "html": design.html,
        "css": design.css,
        "datasets": [
            {"name": source_name(dataset), "columns": dataset.columns}
            for dataset in own_datasets(request).defer("content")
        ],
        "snippets": [
            {"id": item.pk, "name": item.name, "size": list(item.size)}
            for item in own(request, Design).filter(kind=Design.Kind.SNIPPET).order_by("name")
            if item.pk != design.pk
        ],
        "images": list(own(request, Image).values("id", "name")),
        "pictures": PICTURES,
        "values": sorted(design.report.values) if design.report else [],
        "colours": theme_colours(request, design),
        "icons": list(THEMES),
        "fonts": FONT_NAMES,
    }
    pages = design.report.designs.filter(kind=Design.Kind.PAGE) if design.report else []
    return render(
        request,
        "reports/design.html",
        {
            "design": design,
            "report": design.report,
            "pages": pages,
            "data": data,
            "shell": document(design.name, (width, height)),
        },
    )


@never_cache
@require_POST
def design_save(request, pk):
    """Save the design and return how it looks."""
    design = get_object_or_404(own(request, Design).select_related("report"), pk=pk)
    try:
        sent = json.loads(request.body)
        if not isinstance(sent, dict):
            raise DesignError
        design.body = clean_body(sent.get("body"))
    except ValueError:
        return JsonResponse({"error": "The page didn't send the design properly."}, status=400)
    version = design.version
    if sent.get("version") != version:
        problem = "This was changed in another window. Reload to get that version."
        return JsonResponse({"error": problem}, status=409)
    before = design.name
    if design.kind != Design.Kind.BASE:
        name = clean_name(str(sent.get("name") or ""))
        is_snippet = design.kind == Design.Kind.SNIPPET
        design.name = snippet_name(request, name, design) if is_snippet else name or before
    if design.report is None:
        design.width = number(sent.get("width"), 5, 420, design.width)
        design.height = number(sent.get("height"), 5, 420, design.height)
    design.use_code = sent.get("use_code") is True
    if design.use_code:
        design.html, design.css = (
            str(sent.get(part) or "").replace("\r\n", "\n")[:MAX_CODE] for part in ("html", "css")
        )
    stored = Design.objects.get(pk=pk)
    fields = ("name", "body", "use_code", "html", "css", "width", "height")
    if all(getattr(stored, field) == getattr(design, field) for field in fields):
        return JsonResponse(drawn(request, design, str(sent.get("show") or "")))
    design.version += 1
    fields += ("version",)
    with transaction.atomic():
        if not Design.objects.filter(pk=pk, version=version).update(
            **{field: getattr(design, field) for field in fields}
        ):
            problem = "This was changed in another window. Reload to get that version."
            return JsonResponse({"error": problem}, status=409)
        if design.kind == Design.Kind.SNIPPET and before != design.name:
            others = own(request, Design).filter(use_code=True).exclude(pk=pk)
            rename_snippet(others, before, design.name)
    return JsonResponse(drawn(request, design, str(sent.get("show") or "")))


@never_cache
@require_GET
def column_values(request):
    """Different values in a column, to choose a filter from."""
    wanted, column = request.GET.get("source", ""), request.GET.get("column", "")
    found = {}
    for dataset in own_datasets(request).defer("content"):
        labels = [item["name"] for item in dataset.columns]
        if source_name(dataset) == wanted and column in labels:
            place = labels.index(column)
            for row in dataset.rows():
                found[row[place]] = True
                if len(found) == MAX_CHOICES:
                    break
            break
    return JsonResponse({"values": sorted(found)})
