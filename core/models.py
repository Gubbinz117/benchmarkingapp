from django.conf import settings
from django.db import models


class Backup(models.Model):
    """One nightly backup, or an attempt at one."""

    started_at = models.DateTimeField()
    ok = models.BooleanField()
    on_drive = models.BooleanField(default=False)  # on the backup drive, not the app's own disk
    size = models.PositiveBigIntegerField(default=0)
    detail = models.TextField(blank=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"{self.started_at:%Y-%m-%d %H:%M} {'ok' if self.ok else 'failed'}"


class UpdateRequest(models.Model):
    """An administrator asked for files now. The scheduler gets them."""

    class Kind(models.TextChoices):
        NEW = "new", "New files"
        HISTORY = "history", "Historic files"

    kind = models.CharField(max_length=10, choices=Kind, default=Kind.NEW)
    asked_at = models.DateTimeField()
    asked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    started_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)
    ok = models.BooleanField(default=False)
    detail = models.TextField(blank=True)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                models.Value(1),
                condition=models.Q(finished_at=None),
                name="core_one_open_update",
            )
        ]

    def __str__(self):
        return f"{self.asked_at:%Y-%m-%d %H:%M}"


class CouncilGroup(models.Model):
    """A set of councils someone compares with: My groups. Only its owner sees it."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="+")
    name = models.CharField(max_length=60)
    councils = models.JSONField(default=list)  # the LGBF's names
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "name"], name="core_councilgroup_name")
        ]

    def __str__(self):
        return self.name


class SavedView(models.Model):
    """A page with its filters, saved under a name (user's pick: saved views). Its owner's
    alone, like My groups. The address is this app's own: a path and query, never a site."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="+")
    name = models.CharField(max_length=80)
    address = models.CharField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name", "id"]

    def __str__(self):
        return self.name
