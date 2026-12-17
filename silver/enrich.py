"""Add the calculated columns to the indicator rows, and check published corrections."""

import hashlib
import json
import logging
from collections import defaultdict

from django.db import connection, transaction
from django.utils import timezone

from bronze.models import Snapshot

from .amendments import check_corrections
from .automap import resolve
from .calculate import calculate
from .mappings import BY_SOURCE
from .models import (
    Build,
    CalculatedColumns,
    Enrichment,
    Indicator,
    IndicatorAverage,
    IndicatorEdit,
    IndicatorInfo,
    IndicatorMetadata,
    IndicatorValue,
    MappingChoice,
)
from .properties import defaults
from .read import MappingError, read_rows

logger = logging.getLogger(__name__)

# Raise this when a change to the calculations should redo everything.
ENRICH_VERSION = 1
CORRECTIONS = "lgbf_changelog"
SOURCES = ("lgbf_real", "lgbf_cash", "lgbf_indicator_info", "lgbf_metadata", CORRECTIONS)
INPUTS = (
    "pk",
    "local_authority",
    "year",
    "family_group",
    "value",
    "numerator",
    "denominator",
    "scotland_value",
    "family_value",
    "amendments",
)
WRITTEN = tuple(field.name for field in CalculatedColumns._meta.get_fields())
CORRECTED = ("value", "numerator", "denominator")


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def current_keys() -> dict[str, str]:
    """Change whenever the mapped data, or someone's edits, change."""
    builds = [
        Build.objects.filter(source=source, ok=True).values_list("pk", flat=True).first()
        for source in SOURCES
    ]
    edits = list(IndicatorEdit.objects.order_by("code").values_list("code", "values"))
    return {"data_key": digest([ENRICH_VERSION, builds]), "edits_key": digest(edits)}


def is_current() -> bool:
    last = Enrichment.objects.first()
    return last is not None and current_keys() == {
        "data_key": last.data_key,
        "edits_key": last.edits_key,
    }


def known_codes() -> list[str]:
    codes = set()
    for model in (IndicatorInfo, IndicatorMetadata, IndicatorValue):
        codes.update(model.objects.order_by().values_list("code", flat=True).distinct())
    return sorted(codes)


def read_corrections() -> dict[str, dict[tuple, list]]:
    """Every correction in any saved version of the list, by code, then council and year."""
    mapping = BY_SOURCE[CORRECTIONS]
    choice = MappingChoice.objects.filter(source=CORRECTIONS).first()
    found = defaultdict(lambda: defaultdict(list))
    for snapshot in Snapshot.objects.filter(source=CORRECTIONS).order_by("pk"):
        try:
            items, _, _ = read_rows(mapping, resolve(mapping, snapshot, choice), snapshot)
        except MappingError as error:
            logger.warning("Silver: skipped corrections in %s: %s", snapshot, error)
            continue
        for item in items.values():
            before, after = (
                {name: getattr(item, f"{when}_{name}") for name in CORRECTED}
                for when in ("old", "new")
            )
            found[item.code][item.local_authority, item.year].append(
                (snapshot.ingested_at, before, after)
            )
    return found


def update_rows(rows: list[dict]) -> None:
    """Write the calculated columns. One prepared statement is far faster than the ORM here."""
    quote = connection.ops.quote_name
    assignments = ", ".join(f"{quote(name)} = %s" for name in WRITTEN)
    table = quote(IndicatorValue._meta.db_table)
    with connection.cursor() as cursor:
        cursor.executemany(
            f"UPDATE {table} SET {assignments} WHERE id = %s",
            [[row[name] for name in (*WRITTEN, "pk")] for row in rows],
        )


def enrich_indicator(code: str, corrections: dict) -> int:
    """Recalculate one indicator. Call inside a transaction."""
    start = defaults(code)
    edit = IndicatorEdit.objects.filter(code=code).first()
    # Ignore edits to properties that no longer exist.
    edited = {name: v for name, v in edit.values.items() if name in start} if edit else {}
    Indicator.objects.filter(code=code).delete()
    IndicatorAverage.objects.filter(code=code).delete()
    indicator = Indicator.objects.create(code=code, edited=sorted(edited), **{**start, **edited})

    count = 0
    for basis in ("real", "cash"):
        rows = list(IndicatorValue.objects.filter(code=code, price_basis=basis).values(*INPUTS))
        results, averages = calculate(rows, indicator)
        for row in results:
            checked = check_corrections(
                row["value"],
                row["amendments"],
                corrections.get((row["local_authority"], row["year"]), []),
                basis,
            )
            row["reported_corrections"] = json.dumps(checked) if checked else None
        update_rows(results)
        IndicatorAverage.objects.bulk_create(
            [IndicatorAverage(code=code, price_basis=basis, **row) for row in averages],
            batch_size=500,
        )
        count += len(results)
    return count


def record(row_count: int) -> Enrichment:
    return Enrichment.objects.create(built_at=timezone.now(), row_count=row_count, **current_keys())


def enrich_stale() -> Enrichment | None:
    """Recalculate everything if the mapped data or the edits changed."""
    if is_current() or not IndicatorValue.objects.exists():
        return None
    with transaction.atomic():
        codes, corrections = known_codes(), read_corrections()
        Indicator.objects.all().delete()
        IndicatorAverage.objects.all().delete()
        result = record(sum(enrich_indicator(code, corrections.get(code, {})) for code in codes))
    logger.info("Silver: %s indicators, %s rows calculated", len(codes), result.row_count)
    return result


def save_edit(code: str, values: dict) -> None:
    """Store one indicator's edits and recalculate just that indicator."""
    with transaction.atomic():
        was_current = is_current()
        if values:
            IndicatorEdit.objects.update_or_create(code=code, defaults={"values": values})
        else:
            IndicatorEdit.objects.filter(code=code).delete()
        enrich_indicator(code, read_corrections().get(code, {}))
        if was_current:  # otherwise the scheduler still has everything else to do
            record(IndicatorValue.objects.exclude(value=None).count())
