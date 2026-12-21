#!/usr/bin/env python3
"""Database backups. The entrypoint runs this BEFORE `manage.py migrate`, and the scheduler
runs it nightly with --daily.

Takes a consistent online copy of every SQLite database in DATA_DIR (default
/data) using SQLite's backup API, which is safe while the app is running and
works in WAL mode. Copies are named <db>-<UTC timestamp>.sqlite3 and go to
BACKUP_DIR/BACKUP_NAME (the server's backup drive, mounted at /backups by the
stack) when BACKUP_DIR holds the drive's .devenv-backups marker. If it doesn't
(drive not mounted, or BACKUP_DIR unset) they go to DATA_DIR/backups instead,
so the migration is still protected. It keeps the newest BACKUP_KEEP copies
per database (default 10). Set BACKUP_ON_START=false to skip. Uses the
standard library only.

Daily copies go in a `daily` folder of their own, so that restarts can't push them out.
BACKUP_DAILY_KEEP are kept (default 14), or 2 if the drive is missing, to spare the disk that
the app runs on. Each is checked, and the last line printed is JSON: where it went, its size
and whether that's the backup drive.
"""

import json
import os
import shutil
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

KEEP_WITHOUT_DRIVE = 2


def copy(db: Path, dest: Path, check: bool) -> None:
    """Copy to a .part file first, so that a copy cut short is never taken for a backup."""
    part = dest.with_name(dest.name + ".part")
    try:
        src = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        dst = sqlite3.connect(part)
        try:
            with dst:
                src.backup(dst)
            if check and (answer := dst.execute("PRAGMA quick_check(1)").fetchone()[0]) != "ok":
                raise RuntimeError(f"the copy of {db.name} is damaged: {answer}")
        finally:
            src.close()
            dst.close()
        os.chmod(part, 0o600)
        part.replace(dest)
    finally:
        for left in dest.parent.glob(part.name + "*"):
            left.unlink(missing_ok=True)


def main(daily: bool) -> int:
    if not daily and os.environ.get("BACKUP_ON_START", "true").lower() in {"0", "false", "no"}:
        return 0
    data = Path(os.environ.get("DATA_DIR", "/data"))
    keep = int(os.environ.get("BACKUP_KEEP") or 10)
    target = os.environ.get("BACKUP_DIR", "")
    on_drive = bool(target) and (Path(target) / ".devenv-backups").exists()
    if on_drive:
        out = Path(target) / (os.environ.get("BACKUP_NAME") or "benchmarkingapp")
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
    if daily:
        out /= "daily"
        out.mkdir(exist_ok=True)
        keep = max(1, int(os.environ.get("BACKUP_DAILY_KEEP") or 14))
        if not on_drive:
            keep = min(keep, KEEP_WITHOUT_DRIVE)
    for left in out.glob("*.part*"):  # from a copy that was cut off
        left.unlink(missing_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")

    size = 0
    dbs = [p for p in data.glob("*.sqlite3") if p.is_file()]
    for db in dbs:
        if db.stat().st_size == 0:
            continue
        # Never let a nightly copy fill the disk, least of all the one the app runs on.
        needed = db.stat().st_size * (1.2 if on_drive else 3)
        if daily and shutil.disk_usage(out).free < needed:
            raise RuntimeError(f"not enough free space for a copy of {db.name}")
        dest = out / f"{db.stem}-{stamp}.sqlite3"
        copy(db, dest, check=daily)
        size += dest.stat().st_size
        print(f"[backup] {db.name} -> {dest}", flush=True)

        old = sorted(out.glob(f"{db.stem}-*.sqlite3"))[:-keep] if keep > 0 else []
        for f in old:
            f.unlink(missing_ok=True)
    if daily:
        print(json.dumps({"folder": str(out), "size": size, "on_drive": on_drive}), flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(daily="--daily" in sys.argv[1:]))
    except Exception as exc:  # a failed backup must stop the migration
        print(f"[backup] FAILED: {exc}", file=sys.stderr, flush=True)
        sys.exit(1)
