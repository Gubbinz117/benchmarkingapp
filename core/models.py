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
