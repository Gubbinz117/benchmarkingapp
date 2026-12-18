"""Tokens people make so that other programs can read their data."""

import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone


def digest(token: str) -> str:
    # Tokens are long and random, so a plain hash is enough: there's nothing to guess.
    return hashlib.sha256(token.encode()).hexdigest()


class Token(models.Model):
    """Lets a program read everything its owner can read through the API. Nothing else.

    The token itself is shown once and not kept.
    """

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="api_tokens")
    name = models.CharField(max_length=80)
    digest = models.CharField(max_length=64, unique=True)
    hint = models.CharField(max_length=12)  # how it starts, to recognise it by
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    last_used_on = models.DateField(null=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return self.name

    @classmethod
    def make(cls, owner, name: str, days: int):
        """A new token, and the text to give the program."""
        text = f"bma_{secrets.token_urlsafe(32)}"
        expires = timezone.now() + timedelta(days=days)
        token = cls.objects.create(
            owner=owner, name=name, digest=digest(text), hint=text[:8], expires_at=expires
        )
        return token, text

    @classmethod
    def find(cls, text: str):
        """The working token with this text, or None."""
        token = cls.objects.select_related("owner").filter(digest=digest(text)).first()
        if not token or token.expired or not token.owner.is_active:
            return None
        today = timezone.localdate()
        if token.last_used_on != today:  # once a day, so that reading rarely has to write
            cls.objects.filter(pk=token.pk).update(last_used_on=today)
        return token

    @property
    def expired(self) -> bool:
        return self.expires_at <= timezone.now()
