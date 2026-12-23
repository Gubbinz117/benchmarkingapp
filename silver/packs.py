"""Rule packs: numbered rules for reading a source, released apart from the app.

A pack is data, never code: `validate` accepts only the shape below, and the app does only
what its own code says with it. The newest pack in the image is installed on first use, so
an install without internet works. Newer packs come from this repo's GitHub releases,
tagged `pack-<source>-<number>`, and are tried on every saved version before they're used.
A pack that would change figures already loaded waits for an administrator.

Order for a column: the install's own choice, the pack, the names in mappings.py, a guess.
"""

import hashlib
import json
import logging
import re
import urllib.request
from functools import cache
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings
from django.db import transaction

ENGINE = 13  # raise when the app learns something new that packs may use
SOURCES = {"lgbf": ("lgbf_real", "lgbf_cash", "lgbf_expenditure", "lgbf_indicator_info",
                    "lgbf_metadata", "lgbf_changelog"),
           "lfr": (), "phs": (), "shr": (), "sepa": (), "nrs": (), "nomis": (), "ashe": (),
           "desnz": (), "ofcom": (), "dwp": (), "sds": (), "csw": (), "fpnc": (), "sch": (),
           "swf": (), "pas": (), "ctx": (), "shs": (), "ccr": (), "ci": (), "hl": (), "pse": (),
           "ndr": (),
           }  # fmt: skip
# Read by tidy.py: tables of any shape, by their packs.
TABLES = (
    "phs", "shr", "sepa", "nrs", "nomis", "ashe", "desnz", "ofcom", "dwp", "sds", "csw", "fpnc",
    "sch", "swf", "pas", "ctx", "shs", "ccr", "ci", "hl", "pse", "ndr",
)  # fmt: skip
# Sources the collector compares and drafts rules for: every one but council spending, whose
# names are settled on the To settle page instead.
WATCHED = ("lgbf", *TABLES)
BUILT_IN = Path(settings.BASE_DIR) / "packs"
MAX_BYTES = 2 * 1024 * 1024
API_HOST, DOWNLOAD_HOSTS = "api.github.com", {"github.com", "objects.githubusercontent.com",
                                              "release-assets.githubusercontent.com"}  # fmt: skip
NAME = re.compile(r"^[\w&,.'()/%# -]{1,200}$")

logger = logging.getLogger(__name__)


class PackError(Exception):
    pass


def text_list(value, where: str, limit: int = 50) -> list[str]:
    if not isinstance(value, list) or len(value) > limit:
        raise PackError(f"{where} must be a list of at most {limit} names")
    for item in value:
        if not isinstance(item, str) or not NAME.match(item):
            raise PackError(f"{where}: {str(item)[:40]!r} isn't an allowed name")
    return value


def exact_keys(value, allowed: set, required: set, where: str) -> dict:
    if not isinstance(value, dict):
        raise PackError(f"{where} must be an object")
    if extra := set(value) - allowed:
        raise PackError(f"{where} has unknown parts: {', '.join(sorted(extra))}")
    if missing := required - set(value):
        raise PackError(f"{where} lacks: {', '.join(sorted(missing))}")
    return value


def validate(data) -> dict:
    """Return the pack if it has exactly the allowed shape, or raise PackError."""
    if not isinstance(data, dict) or data.get("source") not in SOURCES:
        raise PackError("The pack is for an unknown source")
    top = {"source", "number", "made", "engine", "why", "councils"}
    if data["source"] == "lfr":
        top |= {"sections", "last_year", "lines", "returns", "adjustments", "breaks", "costs"}
    elif data["source"] in TABLES:
        top |= {"tables"}
    else:
        top |= {"files", "expected"}
    optional = {"periods"} if data["source"] == "lgbf" else set()
    exact_keys(data, top | optional, top, "The pack")
    for name in ("number", "engine"):
        if type(data[name]) is not int or not 0 < data[name] < 100000:
            raise PackError(f"{name} must be a whole number")
    if not isinstance(data["made"], str) or not re.match(r"^\d{4}-\d{2}-\d{2}$", data["made"]):
        raise PackError("made must be a date like 2026-12-21")
    if not isinstance(data["why"], str) or len(data["why"]) > 1000:
        raise PackError("why must be text of at most 1,000 characters")
    councils = data["councils"]
    if not isinstance(councils, dict) or not 0 < len(councils) <= 100:
        raise PackError("councils must list between 1 and 100 councils")
    for name, spellings in councils.items():
        text_list([name], "councils")
        text_list(spellings, f"councils.{name}")
    if data["source"] == "lfr":
        from . import lfr

        try:
            lfr.validate(data)
        except (lfr.PackShapeError, TypeError) as error:
            raise PackError(str(error)) from error
    elif data["source"] in TABLES:
        from . import tidy

        try:
            tidy.validate(data["tables"])
        except (tidy.ShapeError, TypeError, AttributeError) as error:
            raise PackError(str(error)) from error
    else:
        validate_files(data)
        if "periods" in data:
            from . import periods

            try:
                periods.validate(data["periods"])
            except (periods.ShapeError, TypeError) as error:
                raise PackError(str(error)) from error
    return data


def validate_files(data: dict) -> None:
    """The parts of a pack about files that are one table each."""
    from .mappings import BY_SOURCE

    files = exact_keys(data["files"], set(SOURCES[data["source"]]), set(), "files")
    for key, spec in files.items():
        parts = {"resource_id", "titles", "file_names", "columns", "drop"}
        exact_keys(spec, parts, parts, f"files.{key}")
        if not isinstance(spec["resource_id"], str) or not re.match(
            r"^[0-9a-f-]{36}$", spec["resource_id"]
        ):
            raise PackError(f"files.{key}.resource_id isn't an id")
        text_list(spec["titles"], f"files.{key}.titles")
        text_list(spec["file_names"], f"files.{key}.file_names")
        text_list(spec["drop"], f"files.{key}.drop", 200)
        targets = {column.target for column in BY_SOURCE[key].columns}
        exact_keys(spec["columns"], targets, set(), f"files.{key}.columns")
        for target, names in spec["columns"].items():
            text_list(names, f"files.{key}.columns.{target}")
    expected = exact_keys(data["expected"], {"councils", "indicators"}, set(), "expected")
    for name, value in expected.items():
        if type(value) is not int or not 0 <= value <= 10000:
            raise PackError(f"expected.{name} must be a whole number")


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def built_in(source: str) -> list[tuple[int, bytes]]:
    """The packs shipped in the image, newest first."""
    folder = BUILT_IN / source
    found = []
    for path in folder.glob("*.json") if folder.is_dir() else []:
        if path.stem.isdigit():
            found.append((int(path.stem), path.read_bytes()))
    return sorted(found, reverse=True)


def current(source_key: str) -> dict | None:
    """The rules in use for one file, such as lgbf_real, or None."""
    pack = active_pack(family(source_key))
    return pack.content if pack else None


def family(source_key: str) -> str:
    return next((name for name, keys in SOURCES.items() if source_key in keys), "")


def active_pack(source: str):
    from .models import RulePack

    if not source:
        return None
    pack = RulePack.objects.filter(source=source, state=RulePack.State.ACTIVE).first()
    if pack is None and not RulePack.objects.filter(source=source).exists():
        pack = install_first(source)
    return pack


def install_first(source: str):
    """A new install starts with the newest pack in the image, without asking."""
    from .models import RulePack

    for number, content in built_in(source):
        try:
            data = load(content, source, number)
        except PackError:
            logger.exception("The built-in %s pack %s is invalid", source, number)
            continue
        with transaction.atomic():
            return RulePack.objects.create(
                source=source, number=number, content=data, sha256=digest(content),
                origin="built in", state=RulePack.State.ACTIVE,
            )  # fmt: skip
    return None


def load(content: bytes, source: str, number: int) -> dict:
    try:
        data = json.loads(content)
    except ValueError as error:
        raise PackError("It isn't JSON") from error
    validate(data)
    if data["source"] != source or data["number"] != number:
        raise PackError(f"It says it's {data['source']} no. {data['number']}")
    return data


# The parts other modules use. Each takes the pack's content, or None for no pack.


def column_names(pack: dict | None, source_key: str, target: str) -> tuple[str, ...]:
    if not pack:
        return ()
    return tuple(pack["files"].get(source_key, {}).get("columns", {}).get(target, ()))


def dropped(pack: dict | None, source_key: str) -> tuple[str, ...]:
    return tuple(pack["files"].get(source_key, {}).get("drop", ())) if pack else ()


@cache
def _spellings(frozen: str) -> dict[str, str]:
    from .automap import normalise

    councils = json.loads(frozen)
    found = {}
    for name, others in councils.items():
        for spelling in (name, *others):
            found[normalise(spelling)] = name
    return found


def council_name(pack: dict | None, name: str) -> str:
    """The LGBF's own spelling of a council's name, where the pack knows another."""
    if not pack or not name:
        return name
    from .automap import normalise

    return _spellings(json.dumps(pack["councils"], sort_keys=True)).get(normalise(name), name)


def councils(pack: dict | None) -> frozenset[str]:
    return frozenset(pack["councils"]) if pack else frozenset()


def pack_hash(pack: dict | None) -> str:
    return digest(json.dumps(pack, sort_keys=True).encode()) if pack else ""


# Getting, trying and choosing packs.


def github(url: str, limit: int = MAX_BYTES) -> bytes:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in {API_HOST, *DOWNLOAD_HOSTS}:
        raise PackError(f"Unexpected address for a pack: {parts.hostname}")
    request = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": "benchmarkingapp-packs"}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        content = response.read(limit + 1)
    if len(content) > limit:
        raise PackError("The file is too big")
    return content


def stored_numbers(source: str) -> set[int]:
    from .models import RulePack

    return set(RulePack.objects.filter(source=source).values_list("number", flat=True))


def fetch_new(source: str) -> list:
    """Packs released on GitHub with numbers this install hasn't seen. Public: no token."""
    repo = settings.PACKS_REPO
    if not repo:
        return []
    releases = json.loads(github(f"https://{API_HOST}/repos/{repo}/releases?per_page=100"))
    seen, considered = stored_numbers(source), []
    newest = max(seen, default=0)
    for release in releases if isinstance(releases, list) else []:
        match = re.match(rf"^pack-{source}-(\d+)$", str(release.get("tag_name", "")))
        if not match or int(match[1]) <= newest or release.get("draft"):
            continue
        number = int(match[1])
        asset = next(
            (a for a in release.get("assets", []) if a.get("name") == f"{source}-{number}.json"),
            None,
        )
        if asset is None:
            continue
        content = github(asset["browser_download_url"])
        expected = str(asset.get("digest") or "")
        if expected.startswith("sha256:") and expected[7:] != digest(content):
            considered.append(
                refuse(source, number, content, "downloaded", "Its checksum is wrong")
            )
            continue
        considered.append(consider(source, number, content, "downloaded"))
    return considered


def consider_built_in(source: str) -> list:
    """An app update can bring a newer pack. It's tried like a downloaded one."""
    seen = stored_numbers(source)
    if not seen:
        active_pack(source)  # a new install takes the newest without trying
        return []
    newest = max(seen)
    return [
        consider(source, number, content, "built in")
        for number, content in reversed(built_in(source))
        if number > newest
    ]


def needs_newer_app(content: bytes) -> bool:
    """Asked before checking its shape, which a newer engine may have added to."""
    try:
        engine = json.loads(content)["engine"]
    except ValueError, KeyError, TypeError:
        return False
    return isinstance(engine, int) and engine > ENGINE


def forget_outgrown(source: str) -> None:
    """Forget a downloaded pack an older app refused, if this app brings it, so it's tried again.

    Tried again it's "built in", so one that still can't be used is only refused once more.
    """
    from .models import RulePack

    stored = RulePack.objects.filter(source=source)
    refused = RulePack.State.REFUSED
    used = max(stored.exclude(state=refused).values_list("number", flat=True), default=0)
    ours = [number for number, _ in built_in(source) if number > used]
    stored.filter(state=refused, origin="downloaded", decided_by="", number__in=ours).delete()


def refuse(source, number, content, origin, reason):
    from .accounts_notice import tell
    from .models import RulePack

    pack = RulePack.objects.create(
        source=source, number=number, content={}, sha256=digest(content), origin=origin,
        state=RulePack.State.REFUSED, reason=reason,
    )  # fmt: skip
    logger.warning("Rule pack %s %s refused: %s", source, number, reason)
    tell(f"{source.upper()} rules no. {number} refused", reason)
    return pack


def consider(source: str, number: int, content: bytes, origin: str):
    from .accounts_notice import tell
    from .models import RulePack

    try:
        if needs_newer_app(content):
            return refuse(source, number, content, origin, "It needs a newer version of the app.")
        data = load(content, source, number)
    except PackError as error:
        return refuse(source, number, content, origin, f"It isn't a valid pack: {error}")
    problem, changes = try_pack(data)
    if problem:
        return refuse(source, number, content, origin, problem)
    pack = RulePack.objects.create(
        source=source, number=number, content=data, sha256=digest(content), origin=origin,
        state=RulePack.State.WAITING if changes else RulePack.State.OLD,
        reason=" ".join(changes),
    )  # fmt: skip
    if changes:
        tell(
            f"{source.upper()} rules no. {number} wait for you",
            "They would change figures already loaded.",
        )
    else:
        activate(pack)
    return pack


def try_pack(data: dict) -> tuple[str, list[str]]:
    """Read every saved version with the pack. Return (why it can't be used, what it changes)."""
    if data["source"] == "lfr":
        from . import spending

        return spending.changes(data)
    if data["source"] in TABLES:
        from . import datasets

        return datasets.changes(data)

    from bronze.models import Snapshot

    from .amendments import same
    from .automap import resolve
    from .mappings import BY_SOURCE
    from .models import MappingChoice
    from .read import MappingError, read_rows

    changes = []
    for key in SOURCES[data["source"]]:
        mapping = BY_SOURCE[key]
        choice = MappingChoice.objects.filter(source=key).first()
        latest = None
        for snapshot in Snapshot.objects.filter(source=key).order_by("ingested_at"):
            resolution = resolve(mapping, snapshot, choice, data)
            when = f"{mapping.title} of {snapshot.ingested_at:%-d %b %Y}"
            try:
                if resolution.error:
                    raise MappingError(resolution.error)
                items, _, _ = read_rows(mapping, resolution, snapshot)
            except MappingError as error:
                return f"It can't read {when}: {error}", []
            latest = items
        if latest is None or not mapping.unique:
            continue
        current = {
            tuple(getattr(row, name) for name in mapping.unique): row
            for row in mapping.model.objects.filter(**mapping.constants)
        }
        if not current:
            continue
        gone = len(current.keys() - latest.keys())
        moved = sum(
            1
            for key_, row in latest.items()
            if key_ in current
            and any(
                not same(getattr(current[key_], name), getattr(row, name)) for name in mapping.track
            )
        )
        if gone or moved:
            changes.append(
                f"{mapping.title}: {moved:,} rows' figures would change and {gone:,} rows would go."
            )
    return "", changes


@transaction.atomic
def activate(pack, by: str = "") -> None:
    """Use this pack from now on. The clean data is rebuilt, and checked, on the next build."""
    from .models import RulePack

    RulePack.objects.filter(source=pack.source, state=RulePack.State.ACTIVE).exclude(
        pk=pack.pk
    ).update(state=RulePack.State.OLD)
    pack.state, pack.decided_by = RulePack.State.ACTIVE, by
    pack.save(update_fields=["state", "decided_by"])


def update_all(fetch: bool) -> None:
    """Install or try packs in the image, then, if asked, look for newer ones. Never raises."""
    for source in SOURCES:
        try:
            forget_outgrown(source)
            consider_built_in(source)
            if fetch:
                fetch_new(source)
        except Exception:
            logger.exception("Checking for %s rule packs failed", source)
