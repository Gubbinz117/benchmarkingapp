"""Bronze layer: source files exactly as published, append-only.

Nothing here is ever updated or deleted: database triggers (migration 0002)
reject it. Cleaning, typing and renaming belong in the silver layer.
"""

from django.db import models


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

    class Meta:
        ordering = ["-id"]
        indexes = [models.Index(fields=["source", "-id"], name="bronze_snapshot_latest")]

    def __str__(self):
        return f"{self.source} {self.ingested_at:%Y-%m-%d %H:%M}"


class OriginalFile(models.Model):
    """The published file itself, byte for byte (gzipped)."""

    snapshot = models.OneToOneField(Snapshot, on_delete=models.PROTECT, related_name="original")
    content = models.BinaryField()

    def __str__(self):
        return str(self.snapshot_id)


class Row(models.Model):
    """One source row. `values` holds its cells as text, in `snapshot.columns` order."""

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
