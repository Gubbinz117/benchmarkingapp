from allauth.account.auth_backends import AuthenticationBackend


class Backend(AuthenticationBackend):
    """Sign in by username or email. Turned-off accounts get the usual "doesn't match"."""

    @classmethod
    def _stash_user(cls, user):
        # allauth keeps a turned-off account here to show an "inactive" page. We don't say.
        return None
