"""How the app talks to its owner's collector (docs/NAMES.md).

The collector answers only requests signed with COLLECTOR_KEY. It makes that key itself
(deploy/collector-key.py) and its owner copies it to the app. The key is never sent. Other
installs have no part in this: they get finished rules from GitHub.
"""

import hashlib
import hmac
import json
import logging
import time
import urllib.error
import urllib.request
from pathlib import Path

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.core.cache import cache
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

logger = logging.getLogger(__name__)
PATH = "/api/review"
FRESH = 120  # seconds a signed request can be used for
LIMIT = 2 * 1024 * 1024
TIMEOUT = 8


class CollectorError(Exception):
    """Its text is shown to the administrator."""


def linked() -> bool:
    return bool(settings.COLLECTOR_URL and settings.COLLECTOR_KEY)


def signature(method: str, path: str, when: str, body: bytes) -> str:
    text = "\n".join([method, path, when, hashlib.sha256(body).hexdigest()])
    return hmac.new(settings.COLLECTOR_KEY.encode(), text.encode(), hashlib.sha256).hexdigest()


# The app's side


class NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def call(data: dict | None = None) -> dict:
    method = "GET" if data is None else "POST"
    body, when = b"" if data is None else json.dumps(data).encode(), str(time.time())
    request = urllib.request.Request(
        settings.COLLECTOR_URL + PATH,
        data=None if data is None else body,
        method=method,
        headers={
            "Content-Type": "application/json",
            "X-Time": when,
            "X-Signature": signature(method, PATH, when, body),
        },
    )
    # Straight there: a proxy set for the internet must not see this.
    opener = urllib.request.build_opener(NoRedirects, urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            found = json.loads(response.read(LIMIT))
    except urllib.error.HTTPError as error:
        logger.warning("The collector answered %s %s", error.code, error.reason)
        if error.code == 403:
            raise CollectorError(
                "The collector refused the key. Copy COLLECTOR_KEY from its log again."
            ) from error
        if error.code == 409:
            raise CollectorError(json.loads(error.read(LIMIT)).get("error", "")) from error
        raise CollectorError(f"The collector answered with an error ({error.code}).") from error
    except (OSError, ValueError) as error:
        logger.warning(
            "The collector didn't answer: %s: %s",
            type(error).__name__,
            getattr(error, "reason", error),
        )
        raise CollectorError("The collector didn't answer.") from error
    if not isinstance(found, dict):
        logger.warning("The collector's answer isn't an object: %s", type(found).__name__)
        raise CollectorError("The collector's answer can't be read.")
    return found


# The collector's side


def linked_file() -> Path:
    return Path(settings.DATA_DIR) / "app-linked"  # also read by deploy/collector-key.py


def is_linked() -> bool:
    """Whether the owner's app has ever used the collector's present key."""
    return linked_file().exists()


def allowed(request) -> bool:
    # Refusals are logged with their reason, never the key or signature.
    if not settings.COLLECTOR_KEY:
        logger.warning("Refused a request to the collector's link: it has no key")
        return False
    when, given = request.headers.get("X-Time", ""), request.headers.get("X-Signature", "")
    try:
        if not abs(time.time() - float(when)) <= FRESH:  # so "nan" is refused too
            logger.warning("Refused a request to the collector's link: its time is %r", when[:40])
            return False
    except ValueError:
        logger.warning("Refused a request to the collector's link: no time")
        return False
    expected = signature(request.method, request.path, when, request.body)
    if not hmac.compare_digest(expected.encode(), given.encode()):
        logger.warning("Refused a request to the collector's link: wrong signature (another key?)")
        return False
    # Each signature works once, so a copied request can't be sent again.
    if not cache.add(f"collector-{given}", 1, FRESH * 2 + 10):
        logger.warning("Refused a request to the collector's link: a signature used before")
        return False
    if not is_linked():  # from now on a person sees every draft, and the log hides the key
        linked_file().touch()
    return True


@never_cache
@csrf_exempt
@login_not_required
@require_http_methods(["GET", "POST"])
def review(request):
    from . import drafts
    from .review import ChoiceError

    if not allowed(request):
        return JsonResponse({"error": "Not allowed"}, status=403)
    if request.method == "POST":
        try:
            drafts.answer(json.loads(request.body))
        except (ChoiceError, ValueError, TypeError, AttributeError) as error:
            logger.warning("The app's answer about names wasn't used: %s: %s",
                           type(error).__name__, str(error)[:300])  # fmt: skip
            text = str(error) if isinstance(error, ChoiceError) else "That can't be read."
            return JsonResponse({"error": text}, status=409)
    return JsonResponse(drafts.state())
