from django.urls import path

from bronze.views import original, snapshot
from core import views

urlpatterns = [
    path("", views.home, name="home"),
    path("raw/<int:pk>/", snapshot, name="snapshot"),
    path("raw/<int:pk>/file", original, name="original"),
    path("healthz", views.healthz, name="healthz"),
]
