"""Reports: pages and reusable snippets, designed in the app, filled from gold datasets."""

import re

from django.conf import settings
from django.db import models


class Report(models.Model):
    PAPERS = {"A3": (420, 297), "A4": (297, 210)}  # landscape, in mm

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="+")
    name = models.CharField(max_length=100)
    paper = models.CharField(max_length=2, default="A3", choices=[(p, p) for p in PAPERS])
    landscape = models.BooleanField(default=True)
    values = models.JSONField(default=dict)  # name -> text, used as {{ vars.name }}
    css = models.TextField(blank=True)  # applies to every page
    # Chosen on the report page: {"font", "color", "colours": [...]}, see designs.clean_theme
    theme = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "id"]

    def __str__(self):
        return self.name

    @property
    def size(self) -> tuple[int, int]:
        width, height = self.PAPERS[self.paper]
        return (width, height) if self.landscape else (height, width)


class Design(models.Model):
    """One canvas: a page, what appears on every page of a report, or a reusable snippet.

    `body` is the visual design (see designs.py), which compiles to a Jinja2 template and
    CSS. With `use_code`, the hand-written `html` and `css` are used instead.
    """

    class Kind(models.TextChoices):
        PAGE = "page", "Page"
        BASE = "base", "Every page"
        SNIPPET = "snippet", "Snippet"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="+")
    report = models.ForeignKey(Report, models.CASCADE, null=True, related_name="designs")
    kind = models.CharField(max_length=10, choices=Kind)
    name = models.CharField(max_length=100)  # for a page, also its title; can use {{ each }}
    position = models.PositiveIntegerField(default=0)
    width = models.FloatField(default=100)  # snippets only, in mm
    height = models.FloatField(default=60)
    body = models.JSONField(default=dict)
    use_code = models.BooleanField(default=False)
    html = models.TextField(blank=True)
    css = models.TextField(blank=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["position", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "name"],
                condition=models.Q(kind="snippet"),
                name="reports_snippet_name",
            )
        ]

    def __str__(self):
        return self.name

    @property
    def label(self) -> str:
        """The name, or what it stands for if it's only something like {{ each }}."""
        repeat = self.body.get("repeat")
        if not repeat or not re.fullmatch(r"\s*\{\{[^}]*\}\}\s*", self.name):
            return self.name
        only = [item["value"] for item in repeat["data"]["filters"] if item["is"]]
        return f"A page for each {repeat['column']}" + (f" ({', '.join(only)})" if only else "")

    @property
    def size(self) -> tuple[float, float]:
        return (self.width, self.height) if self.report is None else self.report.size


class Image(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="+")
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=20)
    content = models.BinaryField()

    class Meta:
        ordering = ["name", "id"]

    def __str__(self):
        return self.name


class Export(models.Model):
    """One PDF, or a request for one."""

    class State(models.TextChoices):
        QUEUED = "queued", "Waiting"
        RUNNING = "running", "Making the PDF"
        DONE = "done", "Ready"
        FAILED = "failed", "Failed"

    report = models.ForeignKey(Report, models.CASCADE, related_name="exports")
    state = models.CharField(max_length=10, choices=State, default=State.QUEUED)
    error = models.TextField(blank=True)
    warnings = models.JSONField(default=list)
    pdf = models.BinaryField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"{self.report} {self.state}"

    @property
    def active(self) -> bool:
        return self.state in (self.State.QUEUED, self.State.RUNNING)
