"""Gold layer: datasets people make from their own silver layer with notebooks."""

import csv
import gzip
import io

from django.conf import settings
from django.db import models


class Notebook(models.Model):
    """A flow of building blocks that turns someone's silver layer into the datasets they want.

    `flow` is the flow (see flow.py). Before flows there were notebooks of Python: those have
    no `flow`, keep their `cells` ({"kind": "code" or "text", "source": ...}) and datasets, and
    can't run or be edited any more.
    """

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="+")
    name = models.CharField(max_length=100)
    cells = models.JSONField(default=list)
    flow = models.JSONField(null=True, blank=True)
    keep_updated = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "id"]

    def __str__(self):
        return self.name

    @property
    def is_flow(self) -> bool:
        return self.flow is not None


class Run(models.Model):
    """One run of a flow, with the flow as it was then. With `upto`, a run to show one block.

    `outputs` has, for each block id, {"outputs": {output: sample}, "error", "warning"}.
    """

    class State(models.TextChoices):
        QUEUED = "queued", "Waiting"
        RUNNING = "running", "Running"
        DONE = "done", "Finished"
        FAILED = "failed", "Failed"
        STOPPED = "stopped", "Stopped"

    notebook = models.ForeignKey(Notebook, models.CASCADE, related_name="runs")
    state = models.CharField(max_length=10, choices=State, default=State.QUEUED)
    automatic = models.BooleanField(default=False)
    cells = models.JSONField(default=list)
    flow = models.JSONField(null=True)
    upto = models.CharField(max_length=10, blank=True)
    outputs = models.JSONField(default=dict)
    error = models.TextField(blank=True)  # a problem that isn't in one cell
    silver_key = models.CharField(max_length=64, blank=True)  # the silver layer it used
    queued_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-id"]
        indexes = [models.Index(fields=["state", "id"], name="gold_run_state")]

    def __str__(self):
        return f"{self.notebook} {self.state}"

    @property
    def active(self) -> bool:
        return self.state in (self.State.QUEUED, self.State.RUNNING)


class Dataset(models.Model):
    """A table a flow saved in its last successful run."""

    notebook = models.ForeignKey(Notebook, models.CASCADE, related_name="datasets")
    name = models.CharField(max_length=80)
    columns = models.JSONField()  # [{"name", "number", "description" (optional)}]
    row_count = models.PositiveIntegerField()
    content = models.BinaryField()  # compressed CSV with a header row
    created_at = models.DateTimeField()

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["notebook", "name"], name="gold_dataset_unique")
        ]

    def __str__(self):
        return self.name

    def rows(self):
        """Every row as text, without the header."""
        with gzip.open(io.BytesIO(self.content), "rt", encoding="utf-8", newline="") as file:
            reader = csv.reader(file)
            next(reader)
            yield from reader

    def csv_parts(self, start: bytes):
        yield start
        with gzip.open(io.BytesIO(self.content)) as file:
            while part := file.read(1 << 16):
                yield part
