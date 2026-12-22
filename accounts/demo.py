"""The demo link: anyone with it can look around without an account, while an administrator has
it turned on (People). Off by default.

Each visitor gets a temporary account of their own, an ordinary user's, so what they change is
theirs alone and never what everyone shares. It lasts `HOURS`, then the scheduler removes it and
everything it made (every link to a person deletes with them). Account settings, tokens, uploads
and data checks aren't open to visitors (`NOT_IN_DEMO`). How many may start is limited, so the
link can't be used to fill the database.
"""

import secrets
from datetime import timedelta

from django.contrib.auth import login
from django.utils import timezone

from .models import Switches, User

HOURS = 2
AT_ONCE, AN_HOUR = 20, 40
# Pages a visitor can't use: their account, tokens for the API, uploads, and what's shared.
NOT_IN_DEMO = {
    "password", "password-changed", "email", "email-confirm", "account_reauthenticate",
    "api-tokens", "api-token-delete", "image-add", "check-now", "names", "setup", "ask",
    "ask-confirm",
}  # fmt: skip


class DemoClosed(Exception):
    """The demo can't start a visit now. The message says why, for the visitor."""


def is_open() -> bool:
    return Switches.get().demo_open


def is_visitor(user) -> bool:
    return bool(getattr(user, "demo_until", None))


def blocked(user, url_name: str) -> bool:
    return is_visitor(user) and (url_name in NOT_IN_DEMO or url_name.startswith("mfa_"))


def visitors():
    return User.objects.exclude(demo_until=None)


def start(request) -> User:
    """Sign the visitor in to an account of their own. Raises DemoClosed if it can't."""
    if not is_open():
        raise DemoClosed("The demo isn't open at the moment.")
    remove_expired()
    now = timezone.now()
    if visitors().count() >= AT_ONCE or (
        visitors().filter(date_joined__gte=now - timedelta(hours=1)).count() >= AN_HOUR
    ):
        raise DemoClosed("The demo is busy. Try again in a little while.")
    user = User(username=f"demo-{secrets.token_hex(4)}", demo_until=now + timedelta(hours=HOURS))
    user.set_unusable_password()
    user.save()
    login(request, user, backend="accounts.backends.Backend")
    request.session.set_expiry(HOURS * 3600)
    return user


def remove_expired() -> int:
    """Visitors whose time is up, and everything they made."""
    gone = visitors().filter(demo_until__lte=timezone.now())
    return gone.delete()[1].get("accounts.User", 0)
