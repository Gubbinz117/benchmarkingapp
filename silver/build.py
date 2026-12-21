"""Rebuild silver tables from the latest bronze snapshots."""

import hashlib
import json
import logging

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from bronze.models import Snapshot

from . import packs
from .amendments import History
from .automap import CURRENT, GUESSED, MISSING, column_keys, resolve
from .checks import check
from .enrich import enrich_stale
from .mappings import MAPPINGS, Mapping
from .models import Acceptance, Build, IndicatorValue, MappingChoice
from .read import MappingError, read_rows

logger = logging.getLogger(__name__)


class Held(Exception):
    """The new version failed its checks, so the current rows stay."""


def read_history(
    mapping: Mapping, choice, snapshot: Snapshot, hash_now: str, pack=CURRENT
) -> History:
    """Everything known about amendments before this version.

    Normally the current silver rows already hold it. After a mapping change the
    saved versions are read again, because the old rows may have been mapped wrongly.
    """
    history = History(mapping.track)
    older = snapshot.older()
    last = Build.objects.filter(source=mapping.source, ok=True).first()
    if last and last.mapping_hash == hash_now and not earlier_added(last):
        when = last.snapshot.ingested_at
        if when <= snapshot.ingested_at:
            stored = mapping.model.objects.filter(**mapping.constants)
            history.start_from({tuple(getattr(i, n) for n in mapping.unique): i for i in stored})
            older = older.filter(ingested_at__gt=when)
    for version in older:
        resolution = resolve(mapping, version, choice, pack)
        try:
            if resolution.error:
                raise MappingError(resolution.error)
            items, _, _ = read_rows(mapping, resolution, version)
        except MappingError as error:
            logger.warning(
                "Silver %s: skipped %s in the history: %s", mapping.source, version, error
            )
            continue
        history.add_version(items, version.ingested_at)
    return history


def earlier_added(last: Build) -> bool:
    """Whether shared history has since added a version from before the one that was built."""
    return last.snapshot.older().filter(pk__gt=last.saved_up_to or last.snapshot_id).exists()


def mapping_hash(mapping: Mapping, choice: MappingChoice | None, pack=CURRENT) -> str:
    """Changes whenever the mapping, someone's choice or the rule pack does."""
    if pack is CURRENT:
        pack = packs.current(mapping.source)
    chosen = [choice.targets, choice.extras, choice.ignored] if choice else []
    rules = packs.pack_hash(pack)
    return hashlib.sha256(
        f"{mapping.hash}{json.dumps(chosen, sort_keys=True)}{rules}".encode()
    ).hexdigest()


def build(mapping: Mapping, snapshot: Snapshot) -> Build:
    """Replace one source's silver rows, or keep the current ones if it can't be mapped."""
    choice = MappingChoice.objects.filter(source=mapping.source).first()
    resolution = resolve(mapping, snapshot, choice)
    keys = column_keys(snapshot.columns)
    record = Build(
        source=mapping.source,
        snapshot=snapshot,
        mapping_hash=mapping_hash(mapping, choice),
        built_at=timezone.now(),
        saved_up_to=Snapshot.objects.filter(source=mapping.source).aggregate(m=Max("pk"))["m"],
        ok=True,
        columns={
            target: {"key": keys[position], "how": resolution.how[target]}
            for target, position in resolution.positions.items()
        },
        new_columns=[snapshot.columns[position] for position in resolution.new],
        guessed_columns=[
            f"{snapshot.columns[resolution.positions[target]]} as {target}"
            for target in resolution.targets(GUESSED)
        ],
        missing_columns=resolution.targets(MISSING),
    )
    try:
        with transaction.atomic():
            if resolution.error:
                raise MappingError(resolution.error)
            items, record.unreadable_values, record.duplicates = read_rows(
                mapping, resolution, snapshot
            )
            findings = check(mapping, items, resolution)
            record.warnings = findings.warnings
            if findings.problems:
                accepted = Acceptance.objects.filter(
                    source=mapping.source, snapshot=snapshot, mapping_hash=record.mapping_hash
                ).first()
                if accepted is None:
                    record.problems = findings.problems
                    raise Held
                record.accepted_by = accepted.accepted_by
                record.warnings = findings.problems + findings.warnings
            years_before = new_years(mapping, items)
            if mapping.track:
                history = read_history(mapping, choice, snapshot, record.mapping_hash)
                record.withdrawn_rows = len(history.figures.keys() - items.keys())
                record.amended_rows = history.add_version(items, snapshot.ingested_at)
                for key, item in items.items():
                    item.amendments = history.amendments.get(key)
            mapping.model.objects.filter(**mapping.constants).delete()
            mapping.model.objects.bulk_create(items.values(), batch_size=5000)
            record.row_count = len(items)
            record.save()
    except MappingError as error:
        record.ok, record.error = False, str(error)
        record.save()
    except Held:
        record.ok = False
        record.error = "New figures held back by the checks. The current ones stay."
        record.save()
        tell_admins(record, f"{mapping.title}: new figures need a look", "The current ones stay.")
    except Exception:
        # One file must never stop the others, or the app.
        logger.exception("Silver %s: couldn't build %s", mapping.source, snapshot)
        record.ok = False
        record.error = "Something went wrong reading this version. The current figures stay."
        record.problems = []
        record.save()
    else:
        for year in years_before:
            tell_admins(record, f"LGBF {year} figures are in", "They're in your clean data now.")
    level = logging.INFO if record.ok else logging.ERROR
    logger.log(
        level,
        "Silver %s: %s rows, guessed %s, new %s, missing %s, unreadable %s, "
        "duplicates %s, amended %s, withdrawn %s %s",
        mapping.source,
        record.row_count,
        record.guessed_columns,
        record.new_columns,
        record.missing_columns,
        record.unreadable_values,
        record.duplicates,
        record.amended_rows,
        record.withdrawn_rows,
        record.error,
    )
    return record


def new_years(mapping: Mapping, items: dict) -> list[str]:
    """Years in this version that the clean data doesn't have yet, if it has any."""
    if mapping.model is not IndicatorValue or mapping.constants.get("price_basis") != "real":
        return []
    held = set(mapping.model.objects.filter(**mapping.constants).values_list("year", flat=True))
    return sorted({row.year for row in items.values()} - held) if held else []


def tell_admins(record: Build, title: str, message: str) -> None:
    """Once per version. A notice names only the file and year: no councils, figures or people."""
    from accounts.outbox import notify

    earlier = Build.objects.filter(snapshot=record.snapshot, source=record.source)
    if earlier.exclude(pk=record.pk).filter(ok=record.ok).exists():
        return  # rebuilt with the same outcome: already told
    notify(title, f"{message} See the Data page.")


def build_stale() -> list[Build]:
    """Build every source whose snapshot or mapping changed, then recalculate."""
    builds = []
    # One transaction, so nobody sees new figures without their ranks.
    with transaction.atomic():
        for mapping in MAPPINGS:
            snapshot = Snapshot.objects.filter(source=mapping.source).first()
            last = Build.objects.filter(source=mapping.source).first()
            if snapshot is None:
                continue
            choice = MappingChoice.objects.filter(source=mapping.source).first()
            current = (snapshot.pk, mapping_hash(mapping, choice))
            same = last and (last.snapshot_id, last.mapping_hash) == current
            if same and not earlier_added(last):
                continue
            builds.append(build(mapping, snapshot))
        enrich_stale()
    return builds


def rebuild(mapping: Mapping, snapshot: Snapshot) -> Build:
    """Build one source now, then recalculate."""
    with transaction.atomic():
        result = build(mapping, snapshot)
        enrich_stale()
    return result
