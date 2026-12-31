from django.conf import settings
from django.db.models import Max

from accounts.models import AccountRequest
from core import themes
from core.models import SavedView
from gold.models import Notebook
from reports.models import Report
from silver.mappings import MAPPINGS

RECENT = 4
BACK_FROM = {"home", "councils", "council", "search", "data-map"}  # pages worth going back to


def came_from(request) -> tuple[str, str] | None:
    """A link back to the council page, search or data map that led here (user's pick: back
    links), from this app's own pages only. None on those pages themselves."""
    from urllib.parse import parse_qs, urlsplit

    from django.urls import Resolver404, resolve

    here = getattr(request, "resolver_match", None)
    referer = request.META.get("HTTP_REFERER", "")
    if not referer or not here or here.url_name in BACK_FROM or request.GET.get("panel"):
        return None
    parts = urlsplit(referer)
    if parts.netloc != request.get_host() or parts.path == request.path:
        return None
    try:
        there = resolve(parts.path)
    except Resolver404:
        return None
    if there.url_name not in BACK_FROM:
        return None
    href = parts.path + (f"?{parts.query}" if parts.query else "")
    if there.url_name == "council":
        topic = parse_qs(parts.query).get("topic", [""])[0]
        label = there.kwargs.get("name", "")
        if topic and topic != "overview":
            label += ", " + topic.replace("-", " ").capitalize()
    else:
        label = {"home": "Overview", "search": "search results", "data-map": "Data map"}.get(
            there.url_name, "Councils"
        )
    return href, label


def layout(request):
    """What every page needs: the version, and what the sidebar links to."""
    context = {"version": settings.APP_VERSION, "nav_datasets": MAPPINGS}
    user = getattr(request, "user", None)
    if user and user.is_authenticated:
        # Looked up only if the page has a sidebar.
        context["nav_notebooks"] = recent(Notebook, user)
        context["nav_reports"] = recent(Report, user)
        context["came_from"] = came_from(request)
        context["theme_css"] = themes.css(user.theme)
        context["theme_class"] = themes.body_class(user.theme)
        context["nav_views"] = SavedView.objects.filter(owner=user).only("name", "address")[:8]
        if user.is_staff:
            context["nav_requests"] = AccountRequest.objects.exclude(confirmed_at=None).count()
            context["nav_held"] = held_count()
    return context


def recent(model, user):
    return model.objects.filter(owner=user).order_by("-updated_at").only("name")[:RECENT]


def held_count() -> int:
    """Files whose newest version the checks held back."""
    from silver.models import Build

    latest = Build.objects.values("source").annotate(last=Max("id")).values("last")
    return Build.objects.filter(id__in=latest, ok=False).exclude(problems=[]).count()
