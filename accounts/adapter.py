import logging

from allauth.account.adapter import DefaultAccountAdapter
from django.conf import settings
from django.urls import reverse

from .models import User
from .outbox import link, queue_email

logger = logging.getLogger(__name__)

RESET = """Someone asked to reset the password for {username}.

To choose a new password, open this link within a few days:
{url}

If you didn't ask, ignore this email: your password stays as it is."""


class AccountAdapter(DefaultAccountAdapter):
    error_messages = {
        **DefaultAccountAdapter.error_messages,
        "username_password_mismatch": "That username and password don't match an account.",
        "email_password_mismatch": "That email and password don't match an account.",
        "too_many_login_attempts": "Too many failed attempts. Try again in 5 minutes.",
    }

    def is_open_for_signup(self, request):
        return False  # people ask for accounts on our own page instead

    def _get_login_attempts_cache_key(self, request, **credentials):
        """Count guesses by username or email alone.

        allauth includes the site's address, which the visitor sends: adding a made-up port to
        it would start a new count.
        """
        return (credentials.get("username") or credentials.get("email") or "").lower()

    def authentication_failed(self, request, **credentials):
        # Unknown names aren't logged: people sometimes type their password there. Nor are emails.
        known = User.objects.filter(username=credentials.get("username")).first()
        name = known.username if known else "an unknown username or an email"
        logger.warning("Failed sign-in for %s from %s", name, self.get_client_ip(request))

    def get_reset_password_from_key_url(self, key: str) -> str:
        """From APP_URL, so a forged visit can't make a reset link that points elsewhere."""
        uidb36, _, token = key.partition("-")
        return link(
            reverse("account_reset_password_from_key", kwargs={"uidb36": uidb36, "key": token})
        )

    def send_mail(self, template_prefix: str, email: str, context: dict) -> None:
        """Only the reset email comes from allauth; the app writes its own text."""
        if template_prefix == "account/email/password_reset_key" and settings.EMAIL_ENABLED:
            user = context.get("user")
            body = RESET.format(
                username=getattr(user, "username", ""), url=context["password_reset_url"]
            )
            queue_email(email, "Reset your password", body)
