from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    """Someone who can sign in. `is_staff` marks an administrator."""
