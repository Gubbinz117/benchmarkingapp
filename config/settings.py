"""Django settings. Everything environment-specific comes from env vars (see README)."""

import os
from datetime import time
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
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "accounts.middleware.RequireTwoStep",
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

# django-allauth does sign-in, its limits on guessing, and two-step sign-in. Only the pages in
# config/urls.py exist: no sign-up and no email.
ACCOUNT_ADAPTER = "accounts.adapter.AccountAdapter"
ACCOUNT_LOGIN_METHODS = {"username"}
ACCOUNT_SIGNUP_FIELDS = ["username*", "password1*", "password2*"]
ACCOUNT_EMAIL_VERIFICATION = "none"
ACCOUNT_SESSION_REMEMBER = True  # for SESSION_COOKIE_AGE
ACCOUNT_REAUTHENTICATION_METHODS = ["password", "mfa"]
MFA_SUPPORTED_TYPES = ["totp", "recovery_codes"]
MFA_TOTP_ISSUER = "Benchmarking App"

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

# The most memory one notebook run can use. They run one at a time.
try:
    NOTEBOOK_MEMORY_MB = int(os.environ.get("NOTEBOOK_MEMORY_MB") or 768)
except ValueError as error:
    raise ImproperlyConfigured("NOTEBOOK_MEMORY_MB must be a whole number.") from error

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}
