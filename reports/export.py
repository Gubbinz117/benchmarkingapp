"""Make PDFs in the background, one at a time."""

import json
import logging
import os
import signal
import subprocess
import sys
import tempfile
from contextlib import suppress
from pathlib import Path

from django.db import transaction
from django.utils import timezone

from .models import Design, Export
from .render import RenderError, document, render

logger = logging.getLogger(__name__)

KERNEL = Path(__file__).with_name("print_kernel.py")
TIME_LIMIT, MAX_PDF = 150, 60_000_000
KEPT = 5


def stop_leftovers(folder: str) -> None:
    """Chrome outlives its driver if that is stopped. Its folder is on its command line."""
    for process in Path("/proc").iterdir():
        if process.name.isdecimal() and int(process.name) != os.getpid():
            with suppress(OSError):
                if folder.encode() in (process / "cmdline").read_bytes():
                    os.kill(int(process.name), signal.SIGKILL)


def print_pdf(html: str) -> tuple[bytes, list[int]]:
    """Return the PDF and the pages where something doesn't fit its box."""
    with tempfile.TemporaryDirectory(prefix="print-", ignore_cleanup_errors=True) as folder:
        Path(folder, "report.html").write_text(html, encoding="utf-8")
        # Only what Chrome needs: no settings or secrets from this process.
        environment = {"PATH": os.defpath, "HOME": folder, "TMPDIR": folder, "LANG": "C.UTF-8"}
        with open(f"{folder}/report.pdf", "w+b") as pdf, open(f"{folder}/errors", "w+b") as errors:
            try:
                done = subprocess.run(
                    [sys.executable, "-I", "-B", str(KERNEL), folder],
                    stdin=subprocess.DEVNULL,
                    stdout=pdf,
                    stderr=errors,
                    env=environment,
                    cwd=folder,
                    timeout=TIME_LIMIT,
                )
            except subprocess.TimeoutExpired as error:
                raise RenderError("Chrome took too long to make the PDF.") from error
            finally:
                stop_leftovers(folder)
            size = pdf.seek(0, os.SEEK_END)
            pdf.seek(0)
            if done.returncode or pdf.read(5) != b"%PDF-":
                errors.seek(max(0, errors.seek(0, os.SEEK_END) - 3000))
                logger.error("Chrome failed: %s", errors.read().decode(errors="replace"))
                raise RenderError("Chrome couldn't make the PDF. The server's log says why.")
            if size > MAX_PDF:
                raise RenderError("The PDF is too big. Use smaller images or fewer pages.")
            pdf.seek(0)
            clipped = []
            with suppress(OSError, ValueError, TypeError):
                clipped = [int(n) for n in json.loads(Path(folder, "clipped.json").read_text())]
            return pdf.read(), clipped


def execute(export: Export) -> None:
    report = export.report
    Export.objects.filter(pk=export.pk).update(state=Export.State.RUNNING)
    result = {"state": Export.State.DONE, "error": ""}
    try:
        pages = list(report.designs.filter(kind=Design.Kind.PAGE))
        if not pages:
            raise RenderError("The report has no pages yet.")
        made = render(report.owner, report, pages, seconds=60)
        html = document(report.name, report.size, made["html"], made["css"])
        result["pdf"], clipped = print_pdf(html)
        result["warnings"] = made["warnings"]
        if clipped:
            listed = ", ".join(str(number) for number in clipped[:30])
            result["warnings"].append(f"Cut off because it doesn't fit its box: page {listed}")
    except RenderError as problem:
        result = {"state": Export.State.FAILED, "error": str(problem)}
        logger.warning("Report %s: no PDF: %s", report.pk, str(problem)[:500])
    with transaction.atomic():
        Export.objects.filter(pk=export.pk).update(**result, finished_at=timezone.now())
        kept = list(Export.objects.filter(report=report).values_list("pk", flat=True)[:KEPT])
        Export.objects.filter(report=report).exclude(pk__in=kept).delete()
    logger.info("Report %s: export %s %s", report.pk, export.pk, result["state"])


def queue(report) -> Export:
    with transaction.atomic():
        report.exports.filter(state=Export.State.QUEUED).delete()
        return report.exports.create()


def recover() -> None:
    Export.objects.filter(state=Export.State.RUNNING).update(
        state=Export.State.FAILED,
        error="The app restarted while making this. Try again.",
        finished_at=timezone.now(),
    )


def run_next() -> bool:
    from gold.models import Run

    waiting = Export.objects.filter(state=Export.State.QUEUED).defer("pdf")
    # A PDF waits for its owner's flows, so a new report prints with its data (one-click).
    busy = Run.objects.filter(state__in=[Run.State.QUEUED, Run.State.RUNNING])
    waiting = waiting.exclude(report__owner__in=busy.values("notebook__owner"))
    export = waiting.select_related("report__owner").last()
    if export is None:
        return False
    execute(export)
    return True
