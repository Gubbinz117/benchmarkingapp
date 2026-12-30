"""Fill designs with their owner's gold datasets, and lay the result out as one page of HTML."""

import base64
import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
from functools import cache
from pathlib import Path

from django.utils.html import escape

from gold.models import Dataset

from .designs import WEIGHTS, code, data_call, literal, source_name, theme_css
from .models import Design, Image, Report

logger = logging.getLogger(__name__)

HERE = Path(__file__).parent
MAX_DATA, MAX_RESULT = 100_000_000, 60_000_000  # bytes
MEMORY_MB = 512
BUSY = threading.Semaphore(1)  # each render can use a lot of memory, so one per web worker
# Nothing in a report may run scripts or load anything that isn't in the file itself.
POLICY = "default-src 'none'; img-src data:; font-src data:; style-src 'unsafe-inline'"


class RenderError(Exception):
    """Shown to the report's owner."""


def describe(design: Design, names: dict[int, str]) -> tuple[dict, str]:
    """A design as the kernel needs it, and its CSS, which applies only inside it."""
    html, css = code(design, names)
    kind, body = design.kind, design.body
    item = {"id": design.pk, "name": design.name, "html": html, "size": design.size}
    if kind == Design.Kind.PAGE:
        item["plain"] = bool(body.get("plain"))
        item |= {name: body.get(name, "") for name in ("title", "heading")}
        if repeat := body.get("repeat"):
            item["repeat"] = {"data": data_call(repeat["data"]), "column": repeat["column"]}
            item["repeat"]["mix"] = repeat.get("mix", False)
    elif kind == Design.Kind.SNIPPET and body.get("sample"):
        item["sample"] = data_call(body["sample"])
    scope = {"page": f".design-{design.pk}", "base": f".base, .design-{design.pk}"}
    scope["snippet"] = f".snippet-{design.pk}, .design-{design.pk}"
    return item, f"{scope[kind]} {{\n{css}\n}}"


def prepare(owner, report: Report | None, pages: list[Design]) -> tuple[dict, list[str]]:
    snippets = list(Design.objects.filter(owner=owner, kind=Design.Kind.SNIPPET))
    # A design being edited may have changes that the stored one doesn't.
    snippets = [next((page for page in pages if page.pk == item.pk), item) for item in snippets]
    names = {item.pk: item.name for item in snippets}
    job = {"name": report.name if report else "", "values": report.values if report else {}}
    job |= {"pages": [], "snippets": {}, "base": None}
    css = []
    for page in pages:
        item, style = describe(page, names)
        if page.kind != Design.Kind.PAGE:
            item["plain"] = True
        if page.kind == Design.Kind.BASE:
            item["name"] = "Page title"
        job["pages"].append(item)
        css.append(style)
    if len(pages) == 1 and pages[0].kind == Design.Kind.PAGE and report:
        # In the designer, the rest of the report decides the page numbers and contents.
        others = list(report.designs.filter(kind=Design.Kind.PAGE))
        job["pages"] = [
            job["pages"][0]
            if page.pk == pages[0].pk
            else describe(page, names)[0] | {"html": "", "drawn": False}
            for page in others
        ]
    base = report and report.designs.filter(kind=Design.Kind.BASE).first()
    if base and base not in pages:
        job["base"], style = describe(base, names)
        css.insert(0, style)
    for snippet in snippets:
        job["snippets"][snippet.name], style = describe(snippet, names)
        if snippet not in pages:
            css.insert(0, style)
    if report and report.css.strip():
        css.insert(0, report.css)
    if report and (style := theme_css(report.theme)):
        css.insert(0, style)
    return job, css


def write_files(owner, job: dict, folder: str) -> None:
    """Put the job, and only the datasets and images it mentions, in the folder."""
    mentioned = json.dumps([job["pages"], job["snippets"], job["base"]], ensure_ascii=False)
    everything = mentioned.replace('\\"', '"').replace("\\\\", "\\")
    job["datasets"], job["images"], size = {}, {}, 0
    datasets = Dataset.objects.filter(notebook__owner=owner).select_related("notebook")
    for dataset in datasets.defer("content"):
        name = source_name(dataset)
        if name not in everything and literal(name)[1:-1] not in everything:
            continue
        job["datasets"][name] = {"file": dataset.pk, "columns": dataset.columns}
        with open(f"{folder}/{dataset.pk}.csv", "wb") as file:
            for part in dataset.csv_parts(b""):
                size += file.write(part)
                if size > MAX_DATA:
                    raise RenderError("This uses too much data. Make smaller datasets for it.")
    for image in Image.objects.filter(owner=owner).defer("content"):
        if f"image({image.pk})" in everything:
            job["images"][str(image.pk)] = image.kind
            Path(folder, f"image-{image.pk}").write_bytes(image.content)
    Path(folder, "job.json").write_text(json.dumps(job), encoding="utf-8")


def render(owner, report, pages: list[Design], show: str | None = None, seconds: int = 20) -> dict:
    """Return {"html", "css", "pages", "warnings", "choices"}. Raise RenderError."""
    job, css = prepare(owner, report, pages)
    if show is not None:
        job["show"] = show
    if not BUSY.acquire(timeout=30):
        raise RenderError("The server is busy. Try again in a moment.")
    try:
        with tempfile.TemporaryDirectory(prefix="report-") as folder:
            write_files(owner, job, folder)
            result = run_kernel(folder, seconds)
    finally:
        BUSY.release()
    return {**result, "css": css}


def run_kernel(folder: str, seconds: int) -> dict:
    command = [sys.executable, "-I", "-B", str(HERE / "render_kernel.py"), folder]
    command += [str(MEMORY_MB), str(seconds)]
    environment = {"PATH": os.defpath, "HOME": folder, "LANG": "C.UTF-8"}
    with open(f"{folder}/stderr", "w+b") as errors:
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=errors,
            env=environment,
            cwd=folder,
        )
        timer = threading.Timer(seconds + 10, process.kill)
        timer.start()
        try:
            output = process.stdout.read(MAX_RESULT + 1)
        finally:
            timer.cancel()
            process.kill()
            process.wait()
            process.stdout.close()
        errors.seek(0)
        log = errors.read(2000).decode(errors="replace")
    if len(output) > MAX_RESULT:
        raise RenderError("The report is too big. Use fewer pages or smaller images.")
    # Don't trust the answer: the process ran someone's own templates.
    try:
        result = json.loads(output)
        if "refused" in result:
            logger.error("Report sandbox unavailable: %s", result["refused"])
            raise RenderError("Reports can't be made safely on this server, so they're turned off.")
        if "error" in result:
            raise RenderError(str(result["error"])[:2000])
        return {
            "html": str(result["html"]),
            "pages": int(result["pages"]),
            "warnings": [str(item)[:500] for item in result["warnings"][:50]],
            "choices": [str(item)[:500] for item in result["choices"][:300]],
        }
    except (ValueError, KeyError, TypeError) as error:
        logger.warning("Report renderer ended early: %s", log)
        raise RenderError("This took too long or used too much memory.") from error


@cache
def shell_styles() -> str:
    static = HERE / "static" / "reports"
    faces = []
    for weight in WEIGHTS:  # separate files: Chrome can't put a variable font in a PDF properly
        font = base64.b64encode((static / f"open-sans-{weight}.woff2").read_bytes()).decode()
        faces.append(
            f'@font-face {{ font-family: "Open Sans"; font-weight: {weight}; '
            f"src: url(data:font/woff2;base64,{font}) }}"
        )
    return "\n".join([*faces, (static / "page.css").read_text()])


def document(title: str, size, html: str = "", css=()) -> str:
    """A complete page that needs nothing else. The policy comes first, so nothing escapes it."""
    sheets = [
        shell_styles(),
        f"@page {{ size: {size[0]:g}mm {size[1]:g}mm; margin: 0 }}",
        *css,
    ]
    styles = "\n".join(f"<style>{sheet.replace('</', '<\\/')}</style>" for sheet in sheets)
    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{POLICY}">'
        f"<title>{escape(title)}</title>\n{styles}</head>\n<body>{html}</body></html>"
    )
