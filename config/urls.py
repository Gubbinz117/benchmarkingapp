from django.contrib.auth.views import LogoutView
from django.urls import path

from accounts import views as accounts
from bronze.views import original, snapshot
from core import views
from gold import views as gold
from silver.indicator_views import indicator_list, indicator_properties, indicator_results
from silver.views import mapping_page

urlpatterns = [
    path("", views.home, name="home"),
    path("indicators/", indicator_list, name="indicators"),
    path("indicators/<str:code>/", indicator_results, name="indicator"),
    path("indicators/<str:code>/properties/", indicator_properties, name="indicator-properties"),
    path("login/", accounts.SignIn.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("setup/", accounts.setup, name="setup"),
    path("account/", accounts.ChangePassword.as_view(), name="password"),
    path("account/changed/", accounts.password_changed, name="password-changed"),
    path("notebooks/", gold.notebook_list, name="notebooks"),
    path("notebooks/<int:pk>/", gold.notebook_page, name="notebook"),
    path("notebooks/<int:pk>/status", gold.notebook_status, name="notebook-status"),
    path("notebooks/<int:pk>/stop", gold.notebook_stop, name="notebook-stop"),
    path("notebooks/<int:pk>/delete", gold.notebook_delete, name="notebook-delete"),
    path("notebooks/<int:pk>/file", gold.notebook_file, name="notebook-file"),
    path("datasets/<int:pk>/", gold.dataset_page, name="dataset"),
    path("datasets/<int:pk>/file", gold.dataset_file, name="dataset-file"),
    path("people/", accounts.people, name="people"),
    path("people/<int:pk>/", accounts.person, name="person"),
    path("raw/", views.raw, name="raw"),
    path("clean/", views.clean, name="clean"),
    path("raw/<int:pk>/", snapshot, name="snapshot"),
    path("raw/<int:pk>/file", original, name="original"),
    path("mapping/<slug:source>/", mapping_page, name="mapping"),
    path("healthz", views.healthz, name="healthz"),
]
