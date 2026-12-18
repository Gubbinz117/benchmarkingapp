import logging

from allauth.account.adapter import DefaultAccountAdapter

from .models import User

logger = logging.getLogger(__name__)


class AccountAdapter(DefaultAccountAdapter):
    error_messages = {
        **DefaultAccountAdapter.error_messages,
        "username_password_mismatch": "That username and password don't match an account.",
        "too_many_login_attempts": "Too many failed attempts. Try again in 5 minutes.",
    }

    def is_open_for_signup(self, request):
        return False

    def _get_login_attempts_cache_key(self, request, **credentials):
        """Count guesses by username alone.

        allauth includes the site's address, which the visitor sends: adding a made-up port to
        it would start a new count.
        """
        return credentials.get("username", "").lower()

    def authentication_failed(self, request, **credentials):
        # Unknown names aren't logged: people sometimes type their password there.
        known = User.objects.filter(username=credentials.get("username")).first()
        name = known.username if known else "an unknown username"
        logger.warning("Failed sign-in for %s from %s", name, self.get_client_ip(request))
