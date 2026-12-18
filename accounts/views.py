from allauth.account.views import LoginView
from allauth.decorators import rate_limit
from allauth.mfa.models import Authenticator
from allauth.mfa.utils import is_mfa_enabled
from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.views import PasswordChangeView
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from silver.enrich import claim_edits

from .access import admin_required
from .forms import FirstPersonForm, PersonForm
from .models import User


class SignIn(LoginView):
    template_name = "accounts/sign_in.html"

    def get(self, request, *args, **kwargs):
        if not User.objects.exists():
            return redirect("setup")
        return super().get(request, *args, **kwargs)


class ChangePassword(PasswordChangeView):
    template_name = "accounts/password.html"
    success_url = reverse_lazy("password-changed")

    def get_context_data(self, **kwargs):
        return super().get_context_data(**kwargs) | two_step(self.request.user)


def two_step(user):
    return {"two_step": is_mfa_enabled(user), "two_step_required": settings.REQUIRE_TWO_STEP}


def password_changed(request):
    return render(request, "accounts/password.html", {"changed": True} | two_step(request.user))


@never_cache
@login_not_required
@require_http_methods(["GET", "POST"])
@rate_limit(action="login")
def setup(request):
    """Create the first account. Only works while there are none.

    On the internet a stranger could get here first, so that also needs SETUP_CODE.
    """
    if settings.HTTPS_ONLY and not settings.SETUP_CODE and not User.objects.exists():
        return render(request, "accounts/setup.html", {"needs_code": True}, status=403)
    form = FirstPersonForm(request.POST or None)
    with transaction.atomic():  # holds the write lock, so two people can't both be first
        if User.objects.exists():
            return redirect("account_login")
        if request.method == "POST" and form.is_valid():
            form.instance.is_staff = True
            user = form.save()
            claim_edits(user)
            login(request, user)
            return redirect("home")
    return render(request, "accounts/setup.html", {"form": form})


@never_cache
@admin_required
@require_http_methods(["GET", "POST"])
def people(request):
    form = PersonForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("people")
    everyone = User.objects.order_by("-is_active", "username")
    protected = set(Authenticator.objects.values_list("user_id", flat=True))
    return render(
        request, "accounts/people.html", {"form": form, "people": everyone, "protected": protected}
    )


@never_cache
@admin_required
@require_http_methods(["GET", "POST"])
def person(request, pk):
    someone = get_object_or_404(User, pk=pk)
    # Changing only other people means there is always an administrator left.
    if someone == request.user:
        return redirect("password")
    action = request.POST.get("action")
    form = SetPasswordForm(someone, request.POST if action == "password" else None)
    if action == "password" and form.is_valid():
        form.save()
        return redirect("people")
    if action == "delete-tokens":
        someone.api_tokens.all().delete()
        return redirect("person", pk=pk)
    if action == "reset-two-step":
        Authenticator.objects.filter(user=someone).delete()
        return redirect("person", pk=pk)
    changes = {
        "make-admin": {"is_staff": True},
        "remove-admin": {"is_staff": False},
        "turn-off": {"is_active": False},
        "turn-on": {"is_active": True},
    }
    if action in changes:
        User.objects.filter(pk=pk).update(**changes[action])
        return redirect("person", pk=pk)
    tokens = someone.api_tokens.count()
    context = {"someone": someone, "form": form, "tokens": tokens} | two_step(someone)
    return render(request, "accounts/person.html", context)
