"""Move the app's data from the old Docker volume (/data, on the system SSD) to its folder on
the HDD, once (user's request, 2026-12-28: no bulky data on the SSD).

Runs from the entrypoint before the pre-migration backup. Does nothing if the HDD folder has a
database already, or the old volume has none. The database is copied with SQLite's own backup,
so a copy is whole even with a write-ahead log, then checked, then put in place by renaming;
everything else in the volume (Tailscale's state, backups made while the drive was missing) is
copied as it is. The old volume is left as it was, for going back, until it's removed by hand.
Exits non-zero, and moves nothing, if any of it fails.
"""

import os
import shutil
import sqlite3
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

OLD = Path(os.environ.get("OLD_DATA_DIR", "/data"))
NEW = Path(os.environ["DATA_DIR"])
DATABASE = "app.sqlite3"
LEFT = {DATABASE, f"{DATABASE}-wal", f"{DATABASE}-shm"}


def say(message: str) -> None:
    stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
    print(f"{stamp} INFO [move-data] {message}", file=sys.stderr, flush=True)


def counts(path: Path) -> dict[str, int]:
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as db:
        tables = [row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        return {t: db.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}


def main() -> int:
    if (NEW / DATABASE).exists():
        return 0
    if not (OLD / DATABASE).exists() or OLD.resolve() == NEW.resolve():
        say(f"Nothing to move: the data starts afresh in {NEW}")
        return 0
    NEW.mkdir(parents=True, exist_ok=True)
    size = (OLD / DATABASE).stat().st_size
    free = shutil.disk_usage(NEW).free
    if free < 2 * size:
        raise SystemExit(
            f"The HDD has {free / 1e9:.1f} GB free; moving needs {2 * size / 1e9:.1f} GB"
        )
    say(f"Moving the data from the SSD volume to {NEW} ({size / 1e9:.2f} GB database)")
    for item in OLD.iterdir():
        if item.name in LEFT or item.name.startswith(f"{DATABASE}."):
            continue
        target = NEW / item.name
        if item.is_dir():
            shutil.copytree(item, target, symlinks=True, dirs_exist_ok=True)
        else:
            shutil.copy2(item, target)
    part = NEW / f"{DATABASE}.moving"
    part.unlink(missing_ok=True)
    # closing(): a connection's own `with` only commits, and an open one leaves its files behind.
    with closing(sqlite3.connect(OLD / DATABASE)) as source, closing(sqlite3.connect(part)) as copy:
        source.backup(copy)
    with closing(sqlite3.connect(part)) as copy:
        # Without its write-ahead log while it's checked read-only: the app turns it on again.
        copy.execute("PRAGMA journal_mode=DELETE")
        problem = copy.execute("PRAGMA integrity_check").fetchone()[0]
    if problem != "ok":
        part.unlink()
        raise SystemExit(f"The copy failed its check: {problem}")
    before, after = counts(OLD / DATABASE), counts(part)
    if before != after:
        part.unlink()
        different = sorted(t for t in before if before[t] != after.get(t))[:5]
        raise SystemExit(f"The copy's rows differ from the original's: {', '.join(different)}")
    os.replace(part, NEW / DATABASE)
    (NEW / "moved-from-ssd").write_text(datetime.now(UTC).isoformat() + "\n")
    say(
        f"Moved: {sum(after.values()):,} rows in {len(after)} tables, checked. "
        "The old volume is kept until it's removed"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
