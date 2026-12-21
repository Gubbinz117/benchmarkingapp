"""Turn a PDF from standard input into a JSON list of its pages' text. See pdf_text.py."""

import json
import os
import sys
import sysconfig

sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "gold")]
from sandbox import lock_down  # noqa: E402

MAX_PAGES, MEMORY, SECONDS = 400, 700, 50


def main():
    content = sys.stdin.buffer.read()
    libraries = {sysconfig.get_path(name) for name in ("stdlib", "platstdlib", "purelib")}
    system = ["/usr/lib", "/lib", "/lib64", "/dev/null", "/dev/urandom", "/etc/ld.so.cache"]
    lock_down([*libraries, *system], MEMORY, SECONDS)

    import io

    import pypdf

    pages = pypdf.PdfReader(io.BytesIO(content)).pages[:MAX_PAGES]
    json.dump([(page.extract_text() or "")[:50_000] for page in pages], sys.stdout)


main()
