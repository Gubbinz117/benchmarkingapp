"""Keep every original, but parsed rows only for each source's latest version.

Publishers reissue whole files, so storing every version's rows would make the database
several times bigger, and every backup with it. `Snapshot.cells` reads old versions from
their originals instead.
"""

import logging
from itertools import zip_longest

from .models import Row, Snapshot

logger = logging.getLogger(__name__)


def replaced() -> list[Snapshot]:
    """Versions with a newer one, whose rows are still stored."""
    latest, found = set(), []
    for snapshot in Snapshot.objects.order_by("-pk"):
        if snapshot.source in latest and snapshot.rows.exists():
            found.append(snapshot)
        latest.add(snapshot.source)
    return found


def readable(snapshot: Snapshot) -> bool:
    """Whether the saved original gives exactly the stored rows."""
    stored = snapshot.rows.values_list("row_number", "values").iterator(chunk_size=5000)
    pairs = zip_longest(stored, snapshot.original_cells())
    return all(ours == theirs for ours, theirs in pairs)


def compact() -> int:
    """Remove the rows of replaced versions, once they've been read back from the original."""
    removed = 0
    for snapshot in replaced():
        try:
            same = readable(snapshot)
        except Exception:
            logger.exception("Bronze %s: couldn't read the original again", snapshot)
            same = False
        if not same:
            logger.error("Bronze %s: kept its rows, as the original reads differently", snapshot)
            continue
        count, _ = Row.objects.filter(snapshot=snapshot).delete()
        logger.info("Bronze %s: removed %s rows, kept in the original", snapshot, count)
        removed += count
    return removed
