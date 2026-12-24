"""The read-only OData API, and the page where people make tokens for it."""

import base64
import binascii
import json
import logging
from functools import wraps
from itertools import chain, islice
from urllib.parse import urlencode

from allauth.account.decorators import reauthentication_required
from allauth.mfa.utils import is_mfa_enabled
from django import forms
from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.core.exceptions import FieldError
from django.db import Error as DatabaseError
from django.http import HttpResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.gzip import gzip_page
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from . import formats
from .models import Token
from .query import ODataException, Query, QueryError
from .tables import tables

logger = logging.getLogger(__name__)
PAGE_ROWS = 5000
JSON, XML, CSV = "json", "xml", "csv"
CONTENT_TYPES = {
    JSON: "application/json;odata.metadata=minimal;charset=utf-8",
    XML: "application/xml;charset=utf-8",
    CSV: "text/csv;charset=utf-8",
}


# Reading data


def sent_token(request) -> str:
    """From "Authorization: Bearer TOKEN", or Basic with the token as the password."""
    scheme, _, rest = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() == "bearer":
        return rest.strip()
    if scheme.lower() == "basic":
        try:
            username, _, password = base64.b64decode(rest, validate=True).decode().partition(":")
        except binascii.Error, UnicodeDecodeError:
            return ""
        return password or username
    return ""


def problem(status: int, message: str) -> HttpResponse:
    body = {"error": {"code": str(status), "message": message}}
    return HttpResponse(json.dumps(body), status=status, content_type=CONTENT_TYPES[JSON])


def api(view):
    """For programs with a token, and for people who are signed in."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if "Authorization" in request.headers:
            token = Token.find(sent_token(request))
            user = token and token.owner
        else:
            user = request.user if request.user.is_authenticated else None
        if not user:
            response = problem(401, "Send an API token that hasn't expired. Make one in the app.")
            response["WWW-Authenticate"] = 'Basic realm="Benchmarking App", charset="UTF-8"'
        elif settings.REQUIRE_TWO_STEP and not is_mfa_enabled(user):
            response = problem(403, "Sign in to the app and set up two-step sign-in first.")
        else:
            try:
                response = view(request, user, *args, **kwargs)
            except QueryError as error:
                response = problem(error.status, str(error))
        response["OData-Version"] = "4.0"
        return response

    return login_not_required(never_cache(require_safe(gzip_page(wrapper))))


def root_url(request) -> str:
    return request.build_absolute_uri(reverse("api-root"))


@api
def service(request, user):
    body = formats.service_document(root_url(request), tables(user))
    return HttpResponse(body, content_type=CONTENT_TYPES[JSON])


@api
def metadata(request, user):
    return HttpResponse(formats.metadata(tables(user)), content_type=CONTENT_TYPES[XML])


def wanted_format(request) -> str:
    """From $format, or else the Accept header. JSON unless something else is asked for."""
    if text := request.GET.get("$format"):
        name = text.split(";")[0].strip().lower()
        for kind, content_type in CONTENT_TYPES.items():
            if name in {kind, content_type.split(";")[0]}:
                return kind
        raise QueryError("$format must be json, xml or csv.", 406)
    if "text/html" in request.headers.get("Accept", ""):  # a browser, which also lists XML
        return JSON
    options = {"application/json": JSON, "application/xml": XML, "text/xml": XML, "text/csv": CSV}
    return options.get(request.get_preferred_type(list(options)), JSON)


def find_table(user, name: str):
    found = tables(user).get(name.removesuffix("()"))
    if not found:
        raise QueryError(f"There is no table called {name}.", 404)
    return found


def checked(read):
    """Runs a query. What a query can get wrong is reported as its own mistake."""
    try:
        return read()
    except ODataException as error:
        raise QueryError(f"The query has a mistake. {error}") from error
    except DatabaseError as error:
        logger.warning("API query failed in the database: %s: %s", type(error).__name__, error)
        if "locked" in str(error):
            raise QueryError("The data is being updated. Try again in a minute.", 503) from error
        raise QueryError("The query can't be run. Check that its types match.") from error
    except (FieldError, TypeError, ValueError, OverflowError, RecursionError) as error:
        logger.warning("API query couldn't run: %s: %s", type(error).__name__, str(error)[:300])
        raise QueryError("The query can't be run. Check that its types match.") from error


@api
def count(request, user, name):
    table = find_table(user, name)
    options = {key: value for key, value in request.GET.items() if key != "$format"}
    with table.open() as rows:
        number = checked(lambda: Query.read(table, options).matching(rows).count())
    return HttpResponse(str(number), content_type="text/plain;charset=utf-8")


@api
def rows(request, user, name):
    kind = wanted_format(request)
    table = find_table(user, name)
    query = Query.read(table, request.GET.dict())
    if kind == JSON:
        return json_page(request, query)
    parts = whole_table(query, kind)
    first = next(parts)  # runs the query, so mistakes are found before the answer starts
    response = StreamingHttpResponse(chain([first], parts), content_type=CONTENT_TYPES[kind])
    if kind == CSV:
        response["Content-Disposition"] = f'attachment; filename="{table.name}.csv"'
    return response


def json_page(request, query: Query) -> HttpResponse:
    """One page, with a link to the next if there's more. Power BI follows those itself."""
    size, asked = PAGE_ROWS, request.headers.get("Prefer", "").replace(" ", "")
    if "odata.maxpagesize=" in asked:
        text = asked.partition("odata.maxpagesize=")[2].split(",")[0].split(";")[0]
        if text.isascii() and text.isdigit() and 0 < int(text[:9]) < size:
            size = int(text[:9])
    limit = size if query.top is None else min(size, query.top)

    body = {"@odata.context": context(request, query)}
    with query.table.open() as source:

        def read():
            matching = query.matching(source)
            if query.count:
                body["@odata.count"] = matching.count()
            fields = [column.field for column in query.columns]
            page = query.ordered(matching).values_list(*fields)
            return list(page[query.skip : query.skip + limit + 1])  # one more, to see if there is

        found = checked(read)
    body["value"] = formats.json_rows(query.columns, found[:limit])
    if len(found) > limit and (query.top is None or query.top > limit):
        options = request.GET.dict() | {"$skip": query.skip + limit}
        if query.top is not None:
            options["$top"] = query.top - limit
        link = urlencode(options, safe="$")
        body["@odata.nextLink"] = f"{request.build_absolute_uri(request.path)}?{link}"
    return HttpResponse(json.dumps(body), content_type=CONTENT_TYPES[JSON])


def context(request, query: Query) -> str:
    names = ",".join(column.name for column in query.columns)
    chosen = f"({names})" if query.selected else ""
    return f"{root_url(request)}$metadata#{query.table.name}{chosen}"


def whole_table(query: Query, kind: str):
    """XML and CSV have nowhere to put a link to the next page, so they get every row."""
    with query.table.open() as source:

        def start():
            matching = query.matching(source)
            total = matching.count() if query.count else None
            found = query.ordered(matching).values_list(*(c.field for c in query.columns))
            end = None if query.top is None else query.skip + query.top
            found = found[query.skip : end].iterator(chunk_size=2000)
            return total, chain(list(islice(found, 1)), found)  # the first row runs the query

        total, found = checked(start)
        if kind == XML:
            yield from formats.xml_parts(query.table, query.columns, found, total)
        else:
            yield from formats.csv_parts(query.columns, found)


# Making tokens


class TokenForm(forms.Form):
    name = forms.CharField(max_length=80, help_text="What will use it, such as Power BI at work.")
    days = forms.TypedChoiceField(
        label="Works for",
        coerce=int,
        initial=90,
        choices=[(30, "30 days"), (90, "90 days"), (365, "1 year")],
    )


def page(request, form, **extra):
    return render(
        request,
        "api/tokens.html",
        {
            "form": form,
            "tokens": request.user.api_tokens.all(),
            "tables": tables(request.user).values(),
            "root": root_url(request),
            **extra,
        },
    )


@never_cache
@require_http_methods(["GET", "POST"])
@reauthentication_required(app="api", allow_get=True)
def tokens(request):
    form = TokenForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        token, text = Token.make(request.user, **form.cleaned_data)
        return page(request, TokenForm(), new=token, text=text)
    return page(request, form)


@require_POST
def token_delete(request, pk):
    get_object_or_404(Token, owner=request.user, pk=pk).delete()
    return redirect("api-tokens")
