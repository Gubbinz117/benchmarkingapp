"""Bronze layer: source files exactly as published, append-only.

Nothing here is ever updated or deleted: database triggers (migrations 0002 and 0003)
reject it. The one exception is the parsed rows of a version that a newer one replaced:
they can be read again from its original, which is always kept (`storage.py`).
Cleaning, typing and renaming belong in the silver layer.
"""

import gzip
from collections.abc import Iterator
from itertools import islice

from django.conf import settings
from django.db import models

from .parse import lines


class Snapshot(models.Model):
    """One version of one source file, saved whole because its content changed."""

    source = models.CharField(max_length=50)
    ingested_at = models.DateTimeField()
    source_modified = models.CharField(max_length=50, blank=True)
    url = models.URLField(max_length=500)
    sha256 = models.CharField(max_length=64)
    size = models.PositiveBigIntegerField()
    encoding = models.CharField(max_length=20)
    columns = models.JSONField()
    row_count = models.PositiveIntegerField()
    # Where the table was found, if not on line 1 of the only sheet: {"sheet", "line"}.
    place = models.JSONField(null=True)

    class Meta:
        # By date, not id: shared history can add an earlier version later (history.py).
        ordering = ["-ingested_at", "-id"]
        indexes = [models.Index(fields=["source", "-id"], name="bronze_snapshot_latest")]

    def __str__(self):
        return f"{self.source} {self.ingested_at:%Y-%m-%d %H:%M}"

    def older(self) -> models.QuerySet:
        """The versions before this one, oldest first."""
        before = Snapshot.objects.filter(source=self.source, ingested_at__lt=self.ingested_at)
        return before.order_by("ingested_at")

    def cells(self, start: int = 0, stop: int | None = None) -> Iterator[tuple[int, list[str]]]:
        """(row number, cells) for each row, whether or not its rows are still stored.

        Always read rows through this. `start` and `stop` count rows from 0, as in a slice.
        """
        if self.rows.exists():
            stored = self.rows.values_list("row_number", "values")[start:stop]
            return stored.iterator(chunk_size=5000)
        return islice(self.original_cells(), start, stop)

    def original_cells(self) -> Iterator[tuple[int, list[str]]]:
        """The same, read from the saved original."""
        file_format = "xlsx" if self.encoding == "xlsx" else "csv"
        _, found = lines(gzip.decompress(self.original.content), file_format, self.place)
        next(found)  # the header
        return enumerate(found, start=1)


class OriginalFile(models.Model):
    """The published file itself, byte for byte (gzipped)."""

    snapshot = models.OneToOneField(Snapshot, on_delete=models.PROTECT, related_name="original")
    content = models.BinaryField()

    def __str__(self):
        return str(self.snapshot_id)


class Row(models.Model):
    """One source row. `values` holds its cells as text, in `snapshot.columns` order.

    Kept only for each source's latest version. Read them with `Snapshot.cells`.
    """

    snapshot = models.ForeignKey(Snapshot, on_delete=models.PROTECT, related_name="rows")
    ingested_at = models.DateTimeField()
    row_number = models.PositiveIntegerField()
    values = models.JSONField()

    class Meta:
        ordering = ["row_number"]
        constraints = [
            models.UniqueConstraint(fields=["snapshot", "row_number"], name="bronze_row_unique")
        ]

    def __str__(self):
        return f"{self.snapshot_id}:{self.row_number}"


class Check(models.Model):
    """One look at one source file, whether or not it had changed."""

    class Outcome(models.TextChoices):
        SAVED = "saved", "New version saved"
        UNCHANGED = "unchanged", "No change"
        FAILED = "failed", "Failed"

    source = models.CharField(max_length=50)
    checked_at = models.DateTimeField()
    outcome = models.CharField(max_length=10, choices=Outcome)
    snapshot = models.ForeignKey(Snapshot, on_delete=models.PROTECT, null=True)
    detail = models.TextField(blank=True)

    class Meta:
        ordering = ["-id"]
        indexes = [models.Index(fields=["source", "-id"], name="bronze_check_latest")]

    def __str__(self):
        return f"{self.source} {self.checked_at:%Y-%m-%d %H:%M} {self.outcome}"


class RemovedService(models.Model):
    """A care service whose personal details are removed (removal.py): from every saved version,
    and from each new file before it's saved. Holds the registration number only, never the
    details removed."""

    number = models.CharField(max_length=20, unique=True)  # the Care Inspectorate's CSNumber
    name_too = models.BooleanField(default=False)  # its name and provider as well
    removed_at = models.DateTimeField()
    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    done_at = models.DateTimeField(null=True)  # blanked in every saved version, by the scheduler
    sent = models.BooleanField(default=False)  # to the owner's collector

    class Meta:
        ordering = ["-removed_at"]

    def __str__(self):
        return self.number


class Blanking(models.Model):
    """While a row is here, its snapshot's original may be rewritten, by removal.py only, within
    one transaction. The database refuses any other change to an original (migration 0006)."""

    snapshot = models.OneToOneField(Snapshot, on_delete=models.CASCADE, related_name="+")

    def __str__(self):
        return str(self.snapshot_id)
