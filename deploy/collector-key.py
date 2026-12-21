"""Print the key that links the collector to its owner's app, making it the first time.

The collector owns it: it's kept beside its data on the HDD, so it survives redeploys, and
nobody else has to invent or pass on a secret. The log shows it only until the app has used
it, because people share logs when they ask for help. A new value for NEW_KEY makes a new key.
"""

import hashlib
import os
import secrets
import sys
from pathlib import Path


def main() -> None:
    folder = Path(os.environ["DATA_DIR"])
    key_file, linked, asked = folder / "app-key", folder / "app-linked", folder / "app-key-asked"
    word = os.environ.get("NEW_KEY", "").strip()
    mark = hashlib.sha256(word.encode()).hexdigest() if word else ""
    before = asked.read_text() if asked.exists() else ""
    key = key_file.read_text().strip() if key_file.exists() else ""
    if len(key) < 32 or (mark and mark != before):
        key = secrets.token_urlsafe(32)
        part = folder / "app-key.part"
        part.unlink(missing_ok=True)
        with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
            file.write(key)
        linked.unlink(missing_ok=True)
        os.replace(part, key_file)
        asked.write_text(mark)
    if linked.exists():
        print("Linked to the app. Its key isn't shown again.", file=sys.stderr)
    else:
        print(
            "To link your app, copy this line into its stack's environment variables. It's a "
            f"secret: don't share this log until it's linked.\nCOLLECTOR_KEY={key}",
            file=sys.stderr,
        )
    print(key)


main()
