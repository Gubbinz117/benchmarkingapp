from django.conf import settings

from silver.mappings import MAPPINGS


def layout(request):
    """What every page needs: the version, and the datasets in the sidebar."""
    return {"version": settings.APP_VERSION, "nav_datasets": MAPPINGS}
