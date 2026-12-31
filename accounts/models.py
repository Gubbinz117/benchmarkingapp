from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.functions import Lower


class User(AbstractUser):
    """Someone who can sign in. `is_staff` marks an administrator."""

    council = models.CharField(max_length=100, blank=True)  # the one their overview shows
    # A demo visitor's account (demo.py): removed, with all it made, after this time.
    demo_until = models.DateTimeField(null=True, blank=True)
    # Their look for the site: style, colours and fonts (core/themes.py; {} is the standard look).
    theme = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                Lower("email"), condition=~models.Q(email=""), name="accounts_user_email_unique"
            )
        ]


class AccountRequest(models.Model):
    """Someone asking for an account. Not a user: nothing can sign in as one until it's approved.

    The password is stored hashed, as for users. With email set up, a request reaches the
    administrators only once its address is confirmed (`confirmed_at`).
    """

    username = models.CharField(max_length=150)
    email = models.EmailField(blank=True)
    password = models.CharField(max_length=128)
    note = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    confirmed_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return self.username


class Switches(models.Model):
    """Settings administrators change on People. There is only ever one row."""

    requests_open = models.BooleanField(default=False)
    demo_open = models.BooleanField(default=False)  # the demo link works (demo.py)
    last_request_notice = models.DateTimeField(null=True)

    def __str__(self):
        return "Switches"

    @classmethod
    def get(cls) -> Switches:
        return cls.objects.get_or_create(pk=1)[0]


class Outbox(models.Model):
    """An email or ntfy notice waiting to be sent by the job runner, which retries it."""

    class Kind(models.TextChoices):
        EMAIL = "email"
        NTFY = "ntfy"

    kind = models.CharField(max_length=10, choices=Kind)
    to = models.CharField(max_length=254, blank=True)
    subject = models.CharField(max_length=200)
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_try = models.DateTimeField(auto_now_add=True)
    error = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["next_try", "id"]

    def __str__(self):
        return f"{self.kind}: {self.subject}"
