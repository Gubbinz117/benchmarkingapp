from datetime import timedelta

from allauth.account import views as allauth_views
from allauth.account.views import LoginView
from allauth.decorators import rate_limit
from allauth.mfa.models import Authenticator
from allauth.mfa.utils import is_mfa_enabled
from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.views import PasswordChangeView
from django.core import signing
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from silver.enrich import claim_edits

from . import demo, emails
from .access import admin_required
from .adapter import AccountAdapter
from .forms import AskForm, EmailForm, FirstPersonForm, PersonForm
from .models import AccountRequest, Outbox, Switches, User
from .outbox import link, notify, queue_email

ASKS_AN_HOUR, MAX_WAITING, MIN_SECONDS = 3, 50, 3
WAITING = "Your request for an account is still waiting for an administrator."


class SignIn(LoginView):
    template_name = "accounts/sign_in.html"

    def get(self, request, *args, **kwargs):
        if not User.objects.exists():
            return redirect("setup")
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        return super().get_context_data(**kwargs) | {
            "can_ask": Switches.get().requests_open,
            "can_demo": Switches.get().demo_open,
            "can_reset": settings.EMAIL_ENABLED,
        }

    def form_invalid(self, form):
        """With the right password, someone still waiting is told so. Others learn nothing."""
        name = str(self.request.POST.get("login", "")).strip()
        password = self.request.POST.get("password", "")
        if name and password:
            for item in AccountRequest.objects.filter(
                Q(username__iexact=name) | Q(email__iexact=name)
            ):
                if item.confirmed_at and check_password(password, item.password):
                    form.errors.clear()
                    form.add_error(None, WAITING)
                    break
        return super().form_invalid(form)


class ChangePassword(PasswordChangeView):
    template_name = "accounts/password.html"
    success_url = reverse_lazy("password-changed")

    def get_context_data(self, **kwargs):
        return super().get_context_data(**kwargs) | two_step(self.request.user)

    def form_valid(self, form):
        response = super().form_valid(form)
        emails.tell_password_changed(self.request.user)
        return response


def two_step(user):
    return {
        "two_step": is_mfa_enabled(user),
        "two_step_required": settings.REQUIRE_TWO_STEP,
        "email_on": settings.EMAIL_ENABLED,
    }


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
    action, done = request.POST.get("action", "add"), request.GET.get("done", "")
    switches = Switches.get()
    form = PersonForm(request.POST if action == "add" else None)
    if request.method == "POST":
        if action == "add" and form.is_valid():
            person = form.save()
            if address := form.cleaned_data.get("email"):
                emails.send_confirmation(person, address)
            return redirect("people")
        if action in ("open", "close"):
            switches.requests_open = action == "open"
            switches.save()
            return redirect("people")
        if action in ("demo-open", "demo-close"):
            switches.demo_open = action == "demo-open"
            switches.save()
            if not switches.demo_open:
                demo.visitors().delete()  # turned off: nobody stays in
            return redirect("people")
        if action == "test-email":
            queue_email(request.user.email, "Test", "Email from the app works.")
            return redirect(f"{reverse_lazy('people')}?done=email")
        if action == "test-notice":
            notify("Test notice", "Notices from the app work.")
            return redirect(f"{reverse_lazy('people')}?done=notice")
    everyone = User.objects.filter(demo_until=None).order_by("-is_active", "username")
    protected = set(Authenticator.objects.values_list("user_id", flat=True))
    context = {
        "form": form,
        "people": everyone,
        "protected": protected,
        "switches": switches,
        "visitors": demo.visitors().count(),
        "demo_hours": demo.HOURS,
        "requests": AccountRequest.objects.exclude(confirmed_at=None),
        "unconfirmed": AccountRequest.objects.filter(confirmed_at=None).count(),
        "email_on": settings.EMAIL_ENABLED,
        "ntfy_on": bool(settings.NTFY_URL),
        "outbox_problem": Outbox.objects.exclude(error="").first(),
        "done": done,
    }
    return render(request, "accounts/people.html", context)


@admin_required
@require_http_methods(["POST"])
def decide(request, pk):
    """Approve or decline an account request. Approving never makes an administrator."""
    item = get_object_or_404(AccountRequest.objects.exclude(confirmed_at=None), pk=pk)
    if request.POST.get("action") == "approve":
        with transaction.atomic():
            if User.objects.filter(username__iexact=item.username).exists():
                return render(
                    request,
                    "accounts/decided.html",
                    {
                        "problem": f"Someone already has the username {item.username}. "
                        "Decline this one."
                    },
                    status=409,
                )
            person = User.objects.create(username=item.username, password=item.password)
            if item.email and not emails.taken(item.email):
                emails.set_email(person, item.email)
            item.delete()
        queue_email(
            person.email,
            "Your account is ready",
            f"An administrator approved your account, {person.username}. Sign in here:\n"
            f"{link(str(reverse_lazy('account_login')))}",
        )
    else:
        queue_email(
            item.email,
            "Your request for an account",
            "An administrator didn't approve your request for an account. "
            "If you think that's a mistake, ask them directly.",
        )
        item.delete()
    return redirect("people")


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


def client_address(request) -> str:
    return AccountAdapter(request).get_client_ip(request) or "unknown"


@never_cache
@login_not_required
@require_http_methods(["GET", "POST"])
def ask(request):
    """Ask for an account. Open only while administrators have turned requests on."""
    if not Switches.get().requests_open:
        raise Http404
    signer = signing.TimestampSigner(salt="accounts.ask-form")
    form = AskForm(request.POST or None)
    if request.method == "POST":
        key = f"ask:{client_address(request)}"
        started = request.POST.get("started", "")
        try:
            signer.unsign(started, max_age=timedelta(hours=2))
            try:
                signer.unsign(started, max_age=MIN_SECONDS)
                problem = True  # sent faster than a person could fill it in
            except signing.SignatureExpired:
                problem = False
        except signing.BadSignature:  # missing, made up or too old
            problem = True
        if problem:
            form.add_error(None, "Something went wrong. Wait a moment and try again.")
        elif (cache.get(key) or 0) >= ASKS_AN_HOUR:
            form.add_error(None, "Too many requests from here. Try again in an hour.")
        elif AccountRequest.objects.count() >= MAX_WAITING:
            form.add_error(None, "Too many requests are waiting. Try again in a few days.")
        if not form.errors and form.is_valid():
            cache.set(key, (cache.get(key) or 0) + 1, 3600)
            return asked(request, form.cleaned_data)
    started = signer.sign("ask")
    return render(request, "accounts/ask.html", {"form": form, "started": started})


def asked(request, data: dict):
    address = data.get("email", "")
    if address and (
        emails.taken(address) or AccountRequest.objects.filter(email__iexact=address).exists()
    ):
        # Say the same as always, so nobody learns who has an account.
        if emails.taken(address):
            queue_email(
                address,
                "You already have an account",
                "Someone asked for an account with this address, but you already have one. "
                f"Sign in or reset your password here:\n{link(str(reverse_lazy('account_login')))}",
            )
        return render(request, "accounts/asked.html", {"check_email": True})
    item = AccountRequest.objects.create(
        username=data["username"],
        email=address,
        password=make_password(data["password1"]),
        note=data["note"].strip(),
        confirmed_at=None if settings.EMAIL_ENABLED else timezone.now(),
    )
    if settings.EMAIL_ENABLED:
        queue_email(
            address,
            "Confirm your email address",
            "To send your request for an account to an administrator, open this link within "
            f"2 days:\n{emails.request_link(item)}\n\nIf you didn't ask, ignore this email.",
        )
        return render(request, "accounts/asked.html", {"check_email": True})
    tell_admins()
    return render(request, "accounts/asked.html", {})


def tell_admins() -> None:
    """One notice an hour at most, however many people ask. No names: they're personal data."""
    with transaction.atomic():
        switches = Switches.get()
        now = timezone.now()
        if switches.last_request_notice and now - switches.last_request_notice < timedelta(hours=1):
            return
        switches.last_request_notice = now
        switches.save()
    notify(
        "Someone has asked for an account", "Approve or decline it on People.", admins_by_email=True
    )


@never_cache
@login_not_required
def ask_confirm(request, token):
    item = emails.request_from(token)
    if item is None:
        return render(request, "accounts/asked.html", {"bad_link": True}, status=400)
    if item.confirmed_at is None:
        item.confirmed_at = timezone.now()
        item.save()
        tell_admins()
    return render(request, "accounts/asked.html", {"confirmed": True})


@never_cache
@require_http_methods(["GET", "POST"])
def email_page(request):
    """Add or change your email address. It changes once you open the link sent to it."""
    if not settings.EMAIL_ENABLED:
        raise Http404
    if request.method == "POST" and request.POST.get("action") == "later":
        request.session["email_asked"] = True
        return redirect("home")
    form = EmailForm(request.user, request.POST or None)
    sent = ""
    if request.method == "POST" and form.is_valid():
        address = form.cleaned_data["email"]
        if not emails.taken(address, request.user):
            emails.send_confirmation(request.user, address)
        sent = address  # the same either way, so nobody learns whose address it is
        request.session["email_asked"] = True
    return render(request, "accounts/email.html", {"form": form, "sent": sent})


@never_cache
@login_not_required
def email_confirm(request, token):
    user = emails.confirm(token)
    return render(
        request,
        "accounts/email_confirmed.html",
        {"ok": user is not None},
        status=200 if user else 400,
    )


def with_email(view):
    """Password reset pages exist only when the app can send email."""

    def wrapper(request, *args, **kwargs):
        if not settings.EMAIL_ENABLED:
            raise Http404
        return view(request, *args, **kwargs)

    return login_not_required(never_cache(wrapper))


reset_password = with_email(allauth_views.password_reset)
reset_password_done = with_email(allauth_views.password_reset_done)
reset_password_from_key = with_email(allauth_views.password_reset_from_key)
reset_password_from_key_done = with_email(allauth_views.password_reset_from_key_done)


def clean_up_requests() -> int:
    """Unconfirmed requests go after 2 days, unanswered ones after 30."""
    now = timezone.now()
    gone, _ = AccountRequest.objects.filter(
        Q(confirmed_at=None, created_at__lt=now - timedelta(days=2))
        | Q(created_at__lt=now - timedelta(days=30))
    ).delete()
    return gone


@login_not_required
@never_cache
@require_http_methods(["GET", "POST"])
def demo_page(request):
    """The demo link. A button starts a visit, so link previews and crawlers never do."""
    if request.method == "POST":
        if request.user.is_authenticated:
            return redirect("home")
        try:
            demo.start(request)
        except demo.DemoClosed as closed:
            return render(request, "accounts/demo.html", {"problem": str(closed)}, status=503)
        return redirect("home")
    status = 200 if demo.is_open() else 404
    return render(request, "accounts/demo.html", {"open": demo.is_open(), "hours": demo.HOURS},
                  status=status)  # fmt: skip
