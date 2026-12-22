from allauth.mfa.utils import is_mfa_enabled
from django.conf import settings
from django.contrib.auth import logout
from django.shortcuts import redirect, render
from django.utils import timezone

from . import demo

# What someone needs to set up two-step sign-in, or leave.
ALLOWED = {"mfa_activate_totp", "account_reauthenticate", "account_logout", "healthz"}


class DemoVisitor:
    """A demo visitor (demo.py) is signed out when their time is up, and can't open the pages
    that aren't in the demo."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view, args, kwargs):
        user = request.user
        if not demo.is_visitor(user):
            return None
        if user.demo_until <= timezone.now():
            logout(request)
            return redirect("demo")
        if demo.blocked(user, request.resolver_match.url_name or ""):
            return render(request, "accounts/demo_blocked.html", status=403)
        return None


class RequireTwoStep:
    """With REQUIRE_TWO_STEP, signed-in people can't do anything else until they've set it up."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view, args, kwargs):
        if (
            settings.REQUIRE_TWO_STEP
            and request.user.is_authenticated
            and not demo.is_visitor(request.user)
            and request.resolver_match.url_name not in ALLOWED
            and not is_mfa_enabled(request.user)
        ):
            return redirect("mfa_activate_totp")


class AskForEmail:
    """With email set up, people without an address are asked for one, once each sign-in."""

    ALLOWED = ALLOWED | {"email", "email-confirm", "password", "mfa_activate_totp"}

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view, args, kwargs):
        if (
            settings.EMAIL_ENABLED
            and request.method == "GET"
            and request.user.is_authenticated
            and not demo.is_visitor(request.user)
            and not request.user.email
            and not request.session.get("email_asked")
            and request.resolver_match.url_name not in self.ALLOWED
        ):
            request.session["email_asked"] = True
            return redirect("email")
