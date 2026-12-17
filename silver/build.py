"""Rebuild silver tables from the latest bronze snapshots."""

import hashlib
import json
import logging

from django.db import transaction
from django.utils import timezone

from bronze.models import Snapshot

from .automap import GUESSED, MISSING, Resolution, column_keys, resolve, to_number
from .mappings import FAIL, MAPPINGS, Mapping
from .models import Build, MappingChoice

logger = logging.getLogger(__name__)


class MappingError(Exception):
    """The snapshot can't be turned into silver rows without a mapping change."""


def convert(mapping: Mapping, resolution: Resolution, width: int, rows, unreadable: dict):
    """Yield a model instance per row, skipping rows with nothing in any mapped column."""
    seen, positions = set(), resolution.positions
    for source_row, values in rows:
        if values and len(values) != width:
            raise MappingError(f"Row {source_row} has {len(values)} cells, expected {width}")
        if not any(values[position].strip() for position in positions.values() if values):
            continue
        fields = {}
        for column in mapping.columns:
            position = positions.get(column.target)
            value = "" if position is None else values[position].strip()
            if column.type == "number":
                try:
                    value = to_number(value)
                except ValueError:
                    problem = unreadable.setdefault(column.target, {"count": 0, "example": value})
                    problem["count"] += 1
                    value = None
            elif not value and column.if_missing == FAIL:
                raise MappingError(f"Row {source_row} has no {column.target}")
            fields[column.target] = value
        if mapping.unique:
            key = tuple(fields[name] for name in mapping.unique)
            if key in seen:
                raise MappingError(f"Row {source_row} repeats {' / '.join(key)}")
            seen.add(key)
        extra = {name: values[position].strip() for name, position in resolution.extras.items()}
        yield mapping.model(source_row=source_row, extra=extra, **mapping.constants, **fields)


def mapping_hash(mapping: Mapping, choice: MappingChoice | None) -> str:
    chosen = [choice.targets, choice.extras, choice.ignored] if choice else []
    return hashlib.sha256(
        f"{mapping.hash}{json.dumps(chosen, sort_keys=True)}".encode()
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
            rows = snapshot.rows.values_list("row_number", "values").iterator(chunk_size=5000)
            items = list(
                convert(mapping, resolution, len(snapshot.columns), rows, record.unreadable_values)
            )
            if not items:
                raise MappingError("The file has no data rows")
            mapping.model.objects.filter(**mapping.constants).delete()
            mapping.model.objects.bulk_create(items, batch_size=5000)
            record.row_count = len(items)
            record.save()
    except MappingError as error:
        record.ok, record.error = False, str(error)
        record.save()
    level = logging.INFO if record.ok else logging.ERROR
    logger.log(
        level,
        "Silver %s: %s rows, guessed %s, new %s, missing %s, unreadable %s %s",
        mapping.source,
        record.row_count,
        record.guessed_columns,
        record.new_columns,
        record.missing_columns,
        record.unreadable_values,
        record.error,
    )
    return record


def build_stale() -> list[Build]:
    """Build every source whose snapshot or mapping changed since its last build."""
    builds = []
    for mapping in MAPPINGS:
        snapshot = Snapshot.objects.filter(source=mapping.source).first()
        last = Build.objects.filter(source=mapping.source).first()
        if snapshot is None:
            continue
        choice = MappingChoice.objects.filter(source=mapping.source).first()
        current = (snapshot.pk, mapping_hash(mapping, choice))
        if last and (last.snapshot_id, last.mapping_hash) == current:
            continue
        builds.append(build(mapping, snapshot))
    return builds
