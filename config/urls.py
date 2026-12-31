from allauth.account.views import reauthenticate
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.views import LogoutView
from django.urls import include, path, re_path
from django.views.generic import RedirectView

from accounts import views as accounts
from api import views as api
from bronze.views import document, original, removals, snapshot
from core import views
from core.health import health
from core.saved import save_view, saved_views
from core.search import search
from gold import views as gold
from reports import views as reports
from silver import council_views
from silver.indicator_views import (
    indicator_detail,
    indicator_drill,
    indicator_edit,
    indicator_list,
    indicator_properties,
    indicator_results,
    indicator_spending,
)
from silver.name_views import names_page
from silver.revision_views import revisions
from silver.views import accept, choose_pack, mapping_page

urlpatterns = [
    path("", views.home, name="home"),
    path("search/", search, name="search"),
    path("views/", saved_views, name="saved-views"),
    path("appearance/", views.appearance, name="appearance"),
    path("health/", health, name="health"),
    path("data/revisions/", revisions, name="revisions"),
    path("views/save", save_view, name="save-view"),
    path("councils/", council_views.councils, name="councils"),
    path("councils/<str:name>/", council_views.council, name="council"),
    path("groups/", council_views.groups, name="groups"),
    path("groups/<int:pk>/", council_views.group, name="group"),
    path("groups/<int:pk>/delete", council_views.delete_group, name="group-delete"),
    path("map/", council_views.data_map, name="data-map"),
    path("indicators/", indicator_list, name="indicators"),
    path("indicators/edit", indicator_edit, name="indicator-edit"),
    path("indicators/<str:code>/", indicator_results, name="indicator"),
    path("indicators/<str:code>/spending/", indicator_spending, name="indicator-spending"),
    path("indicators/<str:code>/detail/", indicator_detail, name="indicator-detail"),
    path("indicators/<str:code>/drill/", indicator_drill, name="indicator-drill"),
    path("indicators/<str:code>/properties/", indicator_properties, name="indicator-properties"),
    # allauth looks these up by name.
    path("login/", accounts.SignIn.as_view(), name="account_login"),
    path("logout/", login_not_required(LogoutView.as_view()), name="account_logout"),
    path("account/confirm/", reauthenticate, name="account_reauthenticate"),
    path("account/two-step/", RedirectView.as_view(pattern_name="password"), name="mfa_index"),
    path("account/two-step/", include("allauth.mfa.urls")),
    path("data/names/", names_page, name="names"),
    path("data/removals/", removals, name="removals"),
    path("data/check", views.check_now, name="check-now"),
    path("data/check/status", views.check_status, name="check-status"),
    path("setup/", accounts.setup, name="setup"),
    path("account/", accounts.ChangePassword.as_view(), name="password"),
    path("account/changed/", accounts.password_changed, name="password-changed"),
    path("account/email/", accounts.email_page, name="email"),
    path("account/email/confirm/<str:token>/", accounts.email_confirm, name="email-confirm"),
    path("account/ask/", accounts.ask, name="ask"),
    path("demo/", accounts.demo_page, name="demo"),
    path("account/ask/confirm/<str:token>/", accounts.ask_confirm, name="ask-confirm"),
    # allauth looks these up by name. They exist only when email is set up.
    path("account/reset/", accounts.reset_password, name="account_reset_password"),
    path("account/reset/sent/", accounts.reset_password_done, name="account_reset_password_done"),
    re_path(
        r"^account/reset/key/(?P<uidb36>[0-9A-Za-z]+)-(?P<key>.+)/$",
        accounts.reset_password_from_key,
        name="account_reset_password_from_key",
    ),
    path(
        "account/reset/done/",
        accounts.reset_password_from_key_done,
        name="account_reset_password_from_key_done",
    ),
    path("flows/", gold.notebook_list, name="notebooks"),
    path("flows/<int:pk>/", gold.notebook_page, name="notebook"),
    path("flows/<int:pk>/save", gold.notebook_save, name="notebook-save"),
    path("flows/<int:pk>/status", gold.notebook_status, name="notebook-status"),
    path("flows/<int:pk>/blocks/<str:block>", gold.block_result, name="block-result"),
    path("flows/<int:pk>/run", gold.notebook_run, name="notebook-run"),
    path("flows/<int:pk>/stop", gold.notebook_stop, name="notebook-stop"),
    path("flows/<int:pk>/delete", gold.notebook_delete, name="notebook-delete"),
    path("flows/<int:pk>/rebuild", gold.notebook_rebuild, name="notebook-rebuild"),
    path("flows/<int:pk>/file", gold.notebook_file, name="notebook-file"),
    path("notebooks/", RedirectView.as_view(pattern_name="notebooks")),  # old addresses
    path("notebooks/<int:pk>/", RedirectView.as_view(pattern_name="notebook")),
    path("datasets/<int:pk>/", gold.dataset_page, name="dataset"),
    path("datasets/<int:pk>/file", gold.dataset_file, name="dataset-file"),
    path("reports/", reports.report_list, name="reports"),
    path("reports/council", reports.council_report, name="council-report"),
    path("reports/<int:pk>/", reports.report_page, name="report"),
    path("reports/<int:pk>/change", reports.report_change, name="report-change"),
    path("reports/<int:pk>/export", reports.report_export, name="report-export"),
    path("reports/<int:pk>/status", reports.report_status, name="report-status"),
    path("reports/files/<int:pk>", reports.export_file, name="export-file"),
    path("reports/snippets/add", reports.snippet_add, name="snippet-add"),
    path("reports/snippets/ready", reports.snippet_ready, name="snippet-ready"),
    path("reports/snippets/<int:pk>/delete", reports.snippet_delete, name="snippet-delete"),
    path("reports/images/add", reports.image_add, name="image-add"),
    path("reports/images/<int:pk>", reports.image_file, name="image"),
    path("reports/images/<int:pk>/delete", reports.image_delete, name="image-delete"),
    path("reports/designs/<int:pk>/", reports.design_page, name="design"),
    path("reports/designs/<int:pk>/save", reports.design_save, name="design-save"),
    path("reports/values", reports.column_values, name="column-values"),
    path("connect/", api.tokens, name="api-tokens"),
    path("connect/<int:pk>/delete", api.token_delete, name="api-token-delete"),
    path("api/odata/", api.service, name="api-root"),
    path("api/odata", api.service),
    path("api/odata/$metadata", api.metadata, name="api-metadata"),
    path("api/odata/<str:name>", api.rows, name="api-rows"),
    path("api/odata/<str:name>/$count", api.count, name="api-count"),
    path("people/", accounts.people, name="people"),
    path("people/<int:pk>/", accounts.person, name="person"),
    path("people/requests/<int:pk>/", accounts.decide, name="decide"),
    path("council", views.choose_council, name="choose-council"),
    path("council-map.svg", views.council_map, name="council-map"),
    path("data/", views.data, name="data"),
    path("raw/", RedirectView.as_view(pattern_name="data")),  # old addresses
    path("clean/", RedirectView.as_view(pattern_name="data")),
    path("raw/<int:pk>/", snapshot, name="snapshot"),
    path("raw/<int:pk>/file", original, name="original"),
    path("raw/<int:pk>/document", document, name="document"),
    path("mapping/<slug:source>/", mapping_page, name="mapping"),
    path("data/<str:source>/accept", accept, name="accept"),
    path("data/rules/<int:pk>", choose_pack, name="choose-pack"),
    path("healthz", views.healthz, name="healthz"),
]
