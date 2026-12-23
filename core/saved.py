"""Saved views (user's pick): any page with its filters, kept under a name in the sidebar.
Deep links make it work: a page's address holds everything it shows."""

from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .models import SavedView

MOST = 200  # each person's


def own_address(address: str) -> str:
    """This app's own page only, never another site."""
    address = address.strip()
    if not address.startswith("/") or address.startswith(("//", "/\\")):
        return ""
    return address if url_has_allowed_host_and_scheme(address, allowed_hosts=None) else ""


@require_POST
def save_view(request):
    address = own_address(request.POST.get("address", ""))
    name = request.POST.get("name", "").strip()[:80]
    if not address or not name:
        return redirect(address or "saved-views")
    if SavedView.objects.filter(owner=request.user).count() < MOST:
        SavedView.objects.create(owner=request.user, name=name, address=address)
    return redirect(address)


@never_cache
def saved_views(request):
    if request.method == "POST":
        item = get_object_or_404(SavedView, pk=request.POST.get("pk"), owner=request.user)
        if request.POST.get("action") == "delete":
            item.delete()
        elif name := request.POST.get("name", "").strip()[:80]:
            item.name = name
            item.save(update_fields=["name"])
        else:
            raise Http404
        return redirect("saved-views")
    items = SavedView.objects.filter(owner=request.user)
    return render(request, "core/saved_views.html", {"items": items})
