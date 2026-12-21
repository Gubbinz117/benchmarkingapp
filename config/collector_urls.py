"""The collector's only pages: its signed API, and its health."""

from django.urls import path

from core.views import healthz
from silver.collector_api import PATH, review

urlpatterns = [
    path(PATH.removeprefix("/"), review, name="review"),
    path("healthz", healthz, name="healthz"),
]
