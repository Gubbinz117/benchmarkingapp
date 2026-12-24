"""Django settings. Everything environment-specific comes from env vars (see README)."""

import os
import re
import sys
from datetime import time, timedelta
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from django.utils.csp import CSP

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name, "")
    return value.strip().lower() in {"1", "true", "yes", "on"} if value else default


def env_list(name: str) -> list[str]:
    return [item.strip() for item in os.environ.get(name, "").split(",") if item.strip()]


APP_VERSION = os.environ.get("APP_VERSION") or "dev"
DEBUG = env_bool("DEBUG")

SECRET_KEY = os.environ.get("SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("Set the SECRET_KEY environment variable.")
    SECRET_KEY = "insecure-development-key"

# The built-in HTTPS address (deploy/tailscale.sh): off, private or public.
TAILSCALE = os.environ.get("TAILSCALE", "").strip().lower() or "off"
if TAILSCALE not in {"off", "private", "public"}:
    raise ImproperlyConfigured("TAILSCALE must be off, private or public.")

# Loopback is always allowed so the container's own health check works.
ALLOWED_HOSTS = [*env_list("ALLOWED_HOSTS"), "localhost", "127.0.0.1"]
if TAILSCALE != "off":
    ALLOWED_HOSTS.append(".ts.net")  # its name there isn't known yet
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")

# For opening the app to the internet. The HTTPS itself comes from a reverse proxy in front,
# so this also trusts the proxy's headers.
HTTPS_ONLY = env_bool("HTTPS_ONLY", TAILSCALE == "public")
if TAILSCALE == "public" and not HTTPS_ONLY:
    raise ImproperlyConfigured(
        "TAILSCALE=public needs HTTPS_ONLY. Leave it empty or set it to true."
    )
REQUIRE_TWO_STEP = env_bool("REQUIRE_TWO_STEP", HTTPS_ONLY)
SETUP_CODE = os.environ.get("SETUP_CODE", "").strip()

# Only trust X-Forwarded-* when a reverse proxy that sets them is in front.
TRUST_PROXY_HEADERS = HTTPS_ONLY or TAILSCALE != "off" or env_bool("TRUST_PROXY_HEADERS")
if TRUST_PROXY_HEADERS:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    # How many proxies add to X-Forwarded-For, so the visitor's own address can't be faked.
    try:
        ALLAUTH_TRUSTED_PROXY_COUNT = int(os.environ.get("PROXY_COUNT") or 1)
    except ValueError as error:
        raise ImproperlyConfigured("PROXY_COUNT must be a whole number.") from error

SECURE_SSL_REDIRECT = HTTPS_ONLY
SECURE_REDIRECT_EXEMPT = [r"^healthz$"]  # the container checks itself over plain HTTP
SECURE_HSTS_SECONDS = 30 * 24 * 60 * 60 if HTTPS_ONLY else 0
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = HTTPS_ONLY
SESSION_COOKIE_AGE = 7 * 24 * 60 * 60

# Pages load nothing from other sites and run only our own script files. The report preview
# is a frame without scripts that inherits this, and reports style themselves inline.
SECURE_CSP = {
    "default-src": [CSP.SELF],
    "style-src": [CSP.SELF, CSP.UNSAFE_INLINE],
    "img-src": [CSP.SELF, "data:", "blob:"],
    "font-src": [CSP.SELF, "data:"],
    "object-src": [CSP.NONE],
    "base-uri": [CSP.NONE],
    "form-action": [CSP.SELF],
    "frame-ancestors": [CSP.NONE],
}

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.humanize",
    "django.contrib.sessions",
    "whitenoise.runserver_nostatic",
    "django.contrib.staticfiles",
    "accounts",
    "core",
    "bronze",
    "silver",
    "gold",
    "reports",
    "api",
    "allauth",
    "allauth.account",
    "allauth.mfa",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # Pages are large tables (a council topic is about 1 MB): sent compressed. Django adds random
    # bytes to each response against BREACH, and masks the CSRF token on every page.
    "django.middleware.gzip.GZipMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "accounts.middleware.DemoVisitor",
    "accounts.middleware.RequireTwoStep",
    "accounts.middleware.AskForEmail",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "account_login"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "account_login"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{name}", "OPTIONS": options}
    for name, options in (
        ("UserAttributeSimilarityValidator", {}),
        ("MinimumLengthValidator", {"min_length": 12}),
        ("CommonPasswordValidator", {}),
        ("NumericPasswordValidator", {}),
    )
]

# Email (docs/EMAIL.md). Without EMAIL_HOST, EMAIL_FROM and APP_URL the app works without it:
# no reset links, and account requests don't need confirming.
EMAIL_HOST = os.environ.get("EMAIL_HOST", "").strip()
try:
    EMAIL_PORT = int(os.environ.get("EMAIL_PORT") or 587)
except ValueError as error:
    raise ImproperlyConfigured("EMAIL_PORT must be a whole number.") from error
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "").strip()
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_SECURITY = (
    (os.environ.get("EMAIL_SECURITY") or ("ssl" if EMAIL_PORT == 465 else "starttls"))
    .strip()
    .lower()
)
if EMAIL_SECURITY not in {"starttls", "ssl", "none"}:
    raise ImproperlyConfigured("EMAIL_SECURITY must be starttls, ssl or none.")
EMAIL_FROM = os.environ.get("EMAIL_FROM", "").strip()
# The address people open the app at, for links in emails. Never taken from a visit.
APP_URL = os.environ.get("APP_URL", "").strip().rstrip("/")
if APP_URL and not APP_URL.startswith(("https://", "http://")):
    raise ImproperlyConfigured("APP_URL must start with https:// or http://.")
EMAIL_ENABLED = bool(EMAIL_HOST and EMAIL_FROM and APP_URL)
DEFAULT_FROM_EMAIL = EMAIL_FROM or "webmaster@localhost"
EMAIL_BACKEND = "accounts.outbox.OutboxBackend"  # the job runner sends them
# ntfy notices for administrators, e.g. https://ntfy.sh/your-secret-topic. No personal data.
NTFY_URL = os.environ.get("NTFY_URL", "").strip()
if NTFY_URL and not NTFY_URL.startswith("https://"):
    raise ImproperlyConfigured("NTFY_URL must start with https://.")
NTFY_TOKEN = os.environ.get("NTFY_TOKEN", "").strip()

# Where newer rule packs come from: a public GitHub repo, owner/name. "off" turns updates off.
# For the collector only (docs/COLLECTOR.md): lets it open pull requests. The app never needs it.
GH_TOKEN = os.environ.get("GH_TOKEN", "").strip()
PACKS_REPO = os.environ.get("PACKS_REPO", "Gubbinz117/benchmarkingapp").strip()
if PACKS_REPO.lower() in ("", "off", "none"):
    PACKS_REPO = ""
elif not re.match(r"^[\w.-]+/[\w.-]+$", PACKS_REPO):
    raise ImproperlyConfigured("PACKS_REPO must look like owner/repo, or be off")
# A new install starts with the published files' earlier versions from here (bronze/history.py).
HISTORY_REPO = os.environ.get("HISTORY_REPO", "Gubbinz117/benchmarkingapp").strip()
if sys.argv[1:2] == ["test"] and "HISTORY_REPO" not in os.environ:
    HISTORY_REPO = ""  # tests never fetch the real history; those that need one set it

if HISTORY_REPO.lower() in ("", "off", "none"):
    HISTORY_REPO = ""
elif not re.match(r"^[\w.-]+/[\w.-]+$", HISTORY_REPO):
    raise ImproperlyConfigured("HISTORY_REPO must look like owner/repo, or be off")
# The link between the app and its owner's collector (docs/NAMES.md). Both need the same key.
# Installs without a collector leave them empty.
COLLECTOR_URL = os.environ.get("COLLECTOR_URL", "").strip().rstrip("/")
if COLLECTOR_URL and not re.match(r"^https?://[^/\s@]+$", COLLECTOR_URL):
    raise ImproperlyConfigured("COLLECTOR_URL must look like http://192.0.2.1:8889")
COLLECTOR_KEY = os.environ.get("COLLECTOR_KEY", "").strip()
if COLLECTOR_KEY and len(COLLECTOR_KEY) < 32:
    raise ImproperlyConfigured("COLLECTOR_KEY must have at least 32 characters.")
if COLLECTOR_URL and not COLLECTOR_KEY:
    raise ImproperlyConfigured("COLLECTOR_URL needs COLLECTOR_KEY, the same as the collector's.")
# Set by deploy/collector.sh: this is the collector, so only its signed API is served.
if env_bool("COLLECTOR"):
    ROOT_URLCONF = "config.collector_urls"
    ALLOWED_HOSTS = ["*"]  # every request must be signed, whatever address it uses

# Only for the collector: whether it also saves the council spending workbooks.
COLLECT_SPENDING = os.environ.get("COLLECT_SPENDING", "true").strip().lower() != "false"
# Only for the collector: which of the other sources it saves and watches: "all" (the default),
# "none", or names such as "phs,ccr". The LGBF is always watched.
COLLECT_SOURCES = [
    n.strip() for n in os.environ.get("COLLECT_SOURCES", "all").split(",") if n.strip()
]
if odd := [name for name in COLLECT_SOURCES if not re.fullmatch(r"[a-z]{2,10}", name)]:
    raise ImproperlyConfigured(f"COLLECT_SOURCES can't name {', '.join(sorted(odd))}")
# Only for the collector: which files' versions it makes public there. "all" (the default): every
# source under the Open Government Licence; "none"; or names such as "lgbf,lfr,ccr", any source's.
# `watch_sources` refuses a name it doesn't know (bronze/history.FAMILIES).
SHARE_HISTORY = [n for n in os.environ.get("SHARE_HISTORY", "all").split(",") if n.strip()]
SHARE_HISTORY = [name.strip() for name in SHARE_HISTORY]
if odd := [name for name in SHARE_HISTORY if not re.fullmatch(r"[a-z]{2,10}", name)]:
    raise ImproperlyConfigured(f"SHARE_HISTORY can't share {', '.join(sorted(odd))}")

# django-allauth does sign-in, its limits on guessing, two-step sign-in and password resets.
# Only the pages in config/urls.py exist: never allauth's own sign-up.
AUTHENTICATION_BACKENDS = ["accounts.backends.Backend"]  # username or email
ACCOUNT_ADAPTER = "accounts.adapter.AccountAdapter"
ACCOUNT_LOGIN_METHODS = {"username", "email"}
ACCOUNT_SIGNUP_FIELDS = ["username*", "password1*", "password2*"]
ACCOUNT_EMAIL_VERIFICATION = "none"  # addresses are only ever stored once confirmed
ACCOUNT_UNIQUE_EMAIL = True
ACCOUNT_PREVENT_ENUMERATION = True
ACCOUNT_EMAIL_NOTIFICATIONS = False  # the app sends its own
ACCOUNT_EMAIL_UNKNOWN_ACCOUNTS = False  # never email an address that has no account
ACCOUNT_SESSION_REMEMBER = True  # for SESSION_COOKIE_AGE
ACCOUNT_REAUTHENTICATION_METHODS = ["password", "mfa"]
MFA_SUPPORTED_TYPES = ["totp", "recovery_codes"]
MFA_TOTP_ISSUER = "Benchmarking App"
# A browser someone chooses to remember needs only the password. A new password, or any change to
# two-step sign-in, makes every remembered browser ask for a code again.
MFA_TRUST_ENABLED = True
MFA_TRUST_COOKIE_AGE = timedelta(days=30)

# The limits are counted here, so every web process must share it. Run `createcachetable`.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "cache",
        "OPTIONS": {"MAX_ENTRIES": 100_000},  # a full cache drops counts that still matter
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "core.context.layout",
            ]
        },
    }
]

DATA_DIR = Path(os.environ.get("DATA_DIR") or BASE_DIR / "data")
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        # deploy/sqlite-backup.py backs up every *.sqlite3 file in DATA_DIR.
        "NAME": DATA_DIR / "app.sqlite3",
        "OPTIONS": {
            "transaction_mode": "IMMEDIATE",
            "timeout": 60,  # a full rebuild holds the write lock for a while
            "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;",
        },
    }
}

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
if not DEBUG:
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
    }

LANGUAGE_CODE = "en-gb"
TIME_ZONE = os.environ.get("TZ") or "Europe/London"
USE_TZ = True

# When the daily Spatial Hub check runs, in TIME_ZONE.
try:
    INGEST_TIME = time.fromisoformat(os.environ.get("INGEST_TIME") or "06:00")
except ValueError as error:
    raise ImproperlyConfigured("INGEST_TIME must look like 06:00.") from error

# Nightly backups (core/upkeep.py runs deploy/sqlite-backup.py), in TIME_ZONE.
BACKUP_DAILY = env_bool("BACKUP_DAILY", True)
BACKUP_DIR = os.environ.get("BACKUP_DIR", "")
try:
    BACKUP_TIME = time.fromisoformat(os.environ.get("BACKUP_TIME") or "02:00")
except ValueError as error:
    raise ImproperlyConfigured("BACKUP_TIME must look like 02:00.") from error

# The most memory one notebook run can use. They run one at a time.
try:
    NOTEBOOK_MEMORY_MB = int(os.environ.get("NOTEBOOK_MEMORY_MB") or 768)
except ValueError as error:
    raise ImproperlyConfigured("NOTEBOOK_MEMORY_MB must be a whole number.") from error

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"role": {"()": "config.logs.Role"}},
    "formatters": {
        "plain": {"format": "%(asctime)s %(levelname)s [%(role)s] %(name)s: %(message)s"}
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "plain", "filters": ["role"]}
    },
    "root": {"handlers": ["console"], "level": "INFO"},
    # Page errors (500s) with their traceback and address, as Django's own handler does only
    # with DEBUG on. The access log is gunicorn's.
    "loggers": {"django.request": {"handlers": ["console"], "level": "ERROR", "propagate": False}},
}
