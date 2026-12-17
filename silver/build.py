"""Rebuild silver tables from the latest bronze snapshots."""

import logging
import math

from django.db import transaction
from django.utils import timezone

from bronze.models import Snapshot

from .mappings import FAIL, MAPPINGS, WARN, Mapping
from .models import Build

logger = logging.getLogger(__name__)


class MappingError(Exception):
    """The snapshot can't be turned into silver rows without a mapping change."""


def normalise(name: str) -> str:
    return "".join(character for character in name.casefold() if character.isalnum())


def match_columns(mapping: Mapping, source_columns: list[str]):
    """Return ({target: position}, new source columns, missing expected targets)."""
    wanted = {normalise(name): column for column in mapping.columns for name in column.names}
    dropped = {normalise(name) for name in mapping.drop}
    positions, new = {}, []
    for position, name in enumerate(source_columns):
        key = normalise(name)
        if column := wanted.get(key):
            if column.target in positions:
                first = source_columns[positions[column.target]]
                raise MappingError(f'Both "{first}" and "{name}" map to {column.target}')
            positions[column.target] = position
        elif key not in dropped:
            new.append(name)
    absent = [column for column in mapping.columns if column.target not in positions]
    if fatal := [column.target for column in absent if column.if_missing == FAIL]:
        raise MappingError(
            f"No source column found for: {', '.join(fatal)}. "
            f"Unrecognised source columns: {', '.join(new) or 'none'}"
        )
    return positions, new, [column.target for column in absent if column.if_missing == WARN]


def to_number(value: str) -> float | None:
    """Raise ValueError for anything that isn't a finite number."""
    if not value:
        return None
    result = float(value.replace(",", ""))
    if not math.isfinite(result):
        raise ValueError(value)
    return result


def convert(mapping: Mapping, positions: dict[str, int], width: int, rows, unreadable: dict):
    """Yield a model instance per row, skipping rows with nothing in any mapped column."""
    seen = set()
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
        yield mapping.model(source_row=source_row, **mapping.constants, **fields)


def build(mapping: Mapping, snapshot: Snapshot) -> Build:
    """Replace one source's silver rows, or keep the current ones if it can't be mapped."""
    record = Build(
        source=mapping.source,
        snapshot=snapshot,
        mapping_hash=mapping.hash,
        built_at=timezone.now(),
        ok=True,
    )
    try:
        with transaction.atomic():
            positions, record.new_columns, record.missing_columns = match_columns(
                mapping, snapshot.columns
            )
            rows = snapshot.rows.values_list("row_number", "values").iterator(chunk_size=5000)
            items = list(
                convert(mapping, positions, len(snapshot.columns), rows, record.unreadable_values)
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
        "Silver %s: %s rows, new columns %s, missing columns %s, unreadable values %s %s",
        mapping.source,
        record.row_count,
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
        if last and last.snapshot_id == snapshot.pk and last.mapping_hash == mapping.hash:
            continue
        builds.append(build(mapping, snapshot))
    return builds
