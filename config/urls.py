from django.urls import path

from bronze.views import original, snapshot
from core import views
from silver.views import mapping_page

urlpatterns = [
    path("", views.home, name="home"),
    path("raw/<int:pk>/", snapshot, name="snapshot"),
    path("raw/<int:pk>/file", original, name="original"),
    path("mapping/<slug:source>/", mapping_page, name="mapping"),
    path("healthz", views.healthz, name="healthz"),
]
