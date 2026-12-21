"""Confirming email addresses, and what the app tells people by email.

An address is only stored once someone opens the link sent to it. The link carries the
account and address, signed, and stops working after a few days or once the password changes.
"""

from allauth.account.models import EmailAddress
from django.core import signing
from django.db import transaction
from django.urls import reverse

from .models import AccountRequest, User
from .outbox import link, queue_email

DAYS = 3
EMAIL_SALT, REQUEST_SALT = "accounts.email", "accounts.request"


def taken(address: str, user=None) -> bool:
    others = User.objects.filter(email__iexact=address)
    if user is not None:
        others = others.exclude(pk=user.pk)
    return others.exists()


def send_confirmation(user: User, address: str) -> None:
    token = signing.dumps({"u": user.pk, "e": address, "p": user.password[-12:]}, salt=EMAIL_SALT)
    url = link(reverse("email-confirm", args=[token]))
    queue_email(
        address,
        "Confirm your email address",
        f"To use this address for the account {user.username}, open this link within {DAYS} days:\n"
        f"{url}\n\nIf you didn't ask for this, ignore this email.",
    )


def confirm(token: str) -> User | None:
    """Store the address a link confirms, or None if the link is wrong or too old."""
    try:
        data = signing.loads(token, salt=EMAIL_SALT, max_age=DAYS * 86400)
    except signing.BadSignature:
        return None
    user = User.objects.filter(pk=data.get("u"), is_active=True).first()
    if user is None or user.password[-12:] != data.get("p") or taken(data["e"], user):
        return None
    old = user.email
    set_email(user, data["e"])
    if old and old.lower() != data["e"].lower():
        queue_email(
            old,
            "Your email address changed",
            f"The email address for {user.username} is now a different one.\n\n"
            "If you didn't do this, tell an administrator.",
        )
    return user


@transaction.atomic
def set_email(user: User, address: str) -> None:
    user.email = address
    user.save(update_fields=["email"])
    EmailAddress.objects.filter(user=user).delete()
    EmailAddress.objects.create(user=user, email=address, verified=True, primary=True)


def request_link(item: AccountRequest) -> str:
    return link(reverse("ask-confirm", args=[signing.dumps(item.pk, salt=REQUEST_SALT)]))


def request_from(token: str) -> AccountRequest | None:
    try:
        pk = signing.loads(token, salt=REQUEST_SALT, max_age=2 * 86400)
    except signing.BadSignature:
        return None
    return AccountRequest.objects.filter(pk=pk).first()


def tell_password_changed(user: User) -> None:
    queue_email(
        user.email,
        "Your password changed",
        f"The password for {user.username} has just been changed, and other sign-ins ended.\n\n"
        "If you didn't do this, reset it straight away or tell an administrator.",
    )
