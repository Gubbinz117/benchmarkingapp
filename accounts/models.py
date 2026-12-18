from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Someone who can sign in. `is_staff` marks an administrator."""

    council = models.CharField(max_length=100, blank=True)  # the one their overview shows
