"""Look after the app's storage: nightly backups, and warnings before something runs out.

Notices are sent once, then weekly while the problem lasts. They name no paths, figures or
people, because they go through someone else's server.
"""

import json
import logging
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from accounts.outbox import notify
from bronze.schedule import last_time

from .models import Backup

logger = logging.getLogger(__name__)
GB = 1024**3
RETRY_AFTER = timedelta(hours=1)
REMIND_AFTER = 7 * 24 * 60 * 60
TIME_LIMIT = 3 * 60 * 60
KEEP_RECORDS = 100


@dataclass
class Disk:
    name: str
    free: int
    total: int
    low: bool


def warn(key: str, problem: bool, title: str, message: str) -> None:
    """Tell administrators about a problem, once a week at most. It resets when it's over."""
    key = f"upkeep:{key}"
    if not problem:
        cache.delete(key)
    elif cache.add(key, True, REMIND_AFTER):
        logger.warning("%s: %s", title, message)
        notify(title, message)


def drive_missing() -> bool:
    """Whether a backup drive is set up but isn't there. Backups then stay on the app's disk."""
    folder = settings.BACKUP_DIR
    return bool(folder) and not (Path(folder) / ".devenv-backups").exists()


def disk(name: str, folder) -> Disk:
    """Low is under 20 GB (10% on a small disk), or under 3 times the database's size.

    Updates and rebuilds need room for a copy or two of the database.
    """
    usage = shutil.disk_usage(folder)
    database = settings.DATABASES["default"]["NAME"]
    size = os.path.getsize(database) if os.path.exists(database) else 0
    least = max(min(20 * GB, usage.total // 10), 3 * size)
    return Disk(name, usage.free, usage.total, usage.free < least)


def disks() -> list[Disk]:
    found = [disk("The app's disk", settings.DATA_DIR)]
    if settings.BACKUP_DIR and not drive_missing():
        found.append(disk("The backup drive", settings.BACKUP_DIR))
    return found


def backup_due(now) -> bool:
    if not settings.BACKUP_DAILY:
        return False
    last = Backup.objects.first()
    if last is None:
        return True
    if not last.ok:
        return now - last.started_at >= RETRY_AFTER
    return last.started_at < last_time(now, settings.BACKUP_TIME)


def back_up() -> Backup:
    """Make a nightly copy in a process of its own, and record how it went."""
    record = Backup(started_at=timezone.now(), ok=False)
    try:
        done = subprocess.run(  # noqa: S603 (our own script, with no input)
            [sys.executable, settings.BASE_DIR / "deploy" / "sqlite-backup.py", "--daily"],
            capture_output=True,
            text=True,
            timeout=TIME_LIMIT,
            env=os.environ | {"DATA_DIR": str(settings.DATA_DIR)},
        )
        if done.returncode:
            record.detail = done.stderr.strip()[-500:]
        else:
            result = json.loads(done.stdout.splitlines()[-1])
            record.ok, record.on_drive = True, result["on_drive"]
            record.size = result["size"]
    except (OSError, ValueError, LookupError, subprocess.SubprocessError) as error:
        record.detail = f"{type(error).__name__}: {error}"[:500]
    record.save()
    Backup.objects.exclude(pk__in=Backup.objects.values("pk")[:KEEP_RECORDS]).delete()
    if record.ok:
        logger.info("Nightly backup: %.1f MB, on the drive: %s", record.size / 1e6, record.on_drive)
    else:
        logger.error("Nightly backup failed: %s", record.detail)
    return record


def look_after() -> None:
    """Called by the scheduler every minute. Never raises: updates must carry on."""
    try:
        if backup_due(timezone.now()):
            record = back_up()
            warn(
                "backup",
                not record.ok,
                "The nightly backup failed",
                "It's tried again every hour. See the Data page.",
            )
        warn(
            "drive",
            drive_missing(),
            "The backup drive isn't there",
            "Backups are staying on the app's own disk, so they don't protect against losing it.",
        )
        for number, item in enumerate(disks()):
            warn(
                f"space{number}",
                item.low,
                f"{item.name} is running low",
                f"{item.free / GB:.0f} GB is free of {item.total / GB:.0f} GB. Make room soon.",
            )
    except Exception:
        logger.exception("Looking after storage failed")
