#!/usr/bin/env python3
"""Pre-migration backup. The entrypoint runs this BEFORE `manage.py migrate`.

Takes a consistent online copy of every SQLite database in DATA_DIR (default
/data) using SQLite's backup API, which is safe while the app is running and
works in WAL mode. Copies are named <db>-<UTC timestamp>.sqlite3 and go to
BACKUP_DIR/BACKUP_NAME (the server's backup drive, mounted at /backups by the
stack) when BACKUP_DIR holds the drive's .devenv-backups marker. If it doesn't
(drive not mounted, or BACKUP_DIR unset) they go to DATA_DIR/backups instead,
so the migration is still protected. It keeps the newest BACKUP_KEEP copies
per database (default 10). Set BACKUP_ON_START=false to skip. Uses the
standard library only.
"""

import os
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path


def main() -> int:
    if os.environ.get("BACKUP_ON_START", "true").lower() in {"0", "false", "no"}:
        return 0
    data = Path(os.environ.get("DATA_DIR", "/data"))
    keep = int(os.environ.get("BACKUP_KEEP", "10"))
    target = os.environ.get("BACKUP_DIR", "")
    if target and (Path(target) / ".devenv-backups").exists():
        out = Path(target) / os.environ.get("BACKUP_NAME", "benchmarkingapp")
    else:
        if target:
            print(
                f"[backup] WARNING: {target} has no .devenv-backups marker "
                "(backup drive not mounted?); using DATA_DIR/backups",
                flush=True,
            )
        out = data / "backups"
    out.mkdir(parents=True, exist_ok=True)
    os.chmod(out, 0o700)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")

    dbs = [p for p in data.glob("*.sqlite3") if p.is_file()]
    for db in dbs:
        if db.stat().st_size == 0:
            continue
        dest = out / f"{db.stem}-{stamp}.sqlite3"
        src = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        dst = sqlite3.connect(dest)
        try:
            with dst:
                src.backup(dst)
        finally:
            src.close()
            dst.close()
        os.chmod(dest, 0o600)
        print(f"[backup] {db.name} -> {dest}", flush=True)

        old = sorted(out.glob(f"{db.stem}-*.sqlite3"))[:-keep] if keep > 0 else []
        for f in old:
            f.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # a failed backup must stop the migration
        print(f"[backup] FAILED: {exc}", file=sys.stderr, flush=True)
        sys.exit(1)
