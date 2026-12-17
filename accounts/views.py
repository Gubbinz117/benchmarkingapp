from django.contrib.auth import login
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.views import LoginView, PasswordChangeView
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from silver.enrich import claim_edits

from .access import admin_required
from .forms import PersonForm, SetupForm
from .models import User


@method_decorator(login_not_required, name="dispatch")
class SignIn(LoginView):
    template_name = "accounts/sign_in.html"
    redirect_authenticated_user = True

    def get(self, request, *args, **kwargs):
        if not User.objects.exists():
            return redirect("setup")
        return super().get(request, *args, **kwargs)


class ChangePassword(PasswordChangeView):
    template_name = "accounts/password.html"
    success_url = reverse_lazy("password-changed")


def password_changed(request):
    return render(request, "accounts/password.html", {"changed": True})


@never_cache
@login_not_required
@require_http_methods(["GET", "POST"])
def setup(request):
    """Create the first account. Only works while there are none."""
    form = SetupForm(request.POST or None)
    with transaction.atomic():  # holds the write lock, so two people can't both be first
        if User.objects.exists():
            return redirect("login")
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
    return render(request, "accounts/people.html", {"form": form, "people": everyone})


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
    changes = {
        "make-admin": {"is_staff": True},
        "remove-admin": {"is_staff": False},
        "turn-off": {"is_active": False},
        "turn-on": {"is_active": True},
    }
    if action in changes:
        User.objects.filter(pk=pk).update(**changes[action])
        return redirect("person", pk=pk)
    return render(request, "accounts/person.html", {"someone": someone, "form": form})
