"""Get the text of a published PDF, page by page.

PDFs come from outside and the reader is complicated, so it runs as a separate process in the
same sandbox as people's flows: no files, no network, limited memory and time.
"""

import json
import logging
import os
import subprocess
import sys
from pathlib import Path

from .models import PdfText

logger = logging.getLogger(__name__)

SECONDS = 60
MAX_RESULT = 10 * 1024 * 1024


class PdfError(Exception):
    pass


def extract(content: bytes) -> list[str]:
    kernel = Path(__file__).with_name("pdf_kernel.py")
    try:
        done = subprocess.run(
            [sys.executable, "-I", str(kernel)],
            input=content,
            capture_output=True,
            timeout=SECONDS,
            cwd="/",
            env={"PATH": os.defpath, "LANG": "C.UTF-8"},
        )
        if done.returncode or len(done.stdout) > MAX_RESULT:
            raise PdfError(done.stderr.decode(errors="replace")[-300:] or "It stopped")
        pages = json.loads(done.stdout)
    except (subprocess.TimeoutExpired, ValueError) as error:
        raise PdfError("The PDF couldn't be read") from error
    if not isinstance(pages, list) or not all(isinstance(page, str) for page in pages):
        raise PdfError("The PDF couldn't be read")
    return pages


def text_of(sha256: str, content) -> list[str]:
    """The pages, read once for each file. `content` gives its bytes. Empty if it can't be."""
    if kept := PdfText.objects.filter(sha256=sha256).first():
        return kept.pages
    try:
        pages = extract(content())
    except PdfError:
        logger.exception("Couldn't read the text of a PDF")
        pages = []
    PdfText.objects.update_or_create(sha256=sha256, defaults={"pages": pages})
    return pages
