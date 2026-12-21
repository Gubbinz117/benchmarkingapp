from django.conf import settings
from django.db.models import Max

from accounts.models import AccountRequest
from gold.models import Notebook
from reports.models import Report
from silver.mappings import MAPPINGS

RECENT = 4


def layout(request):
    """What every page needs: the version, and what the sidebar links to."""
    context = {"version": settings.APP_VERSION, "nav_datasets": MAPPINGS}
    user = getattr(request, "user", None)
    if user and user.is_authenticated:
        # Looked up only if the page has a sidebar.
        context["nav_notebooks"] = recent(Notebook, user)
        context["nav_reports"] = recent(Report, user)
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
