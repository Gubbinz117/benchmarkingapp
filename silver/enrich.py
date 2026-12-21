"""Add the calculated columns to the indicator rows, and check published corrections."""

import hashlib
import json
import logging
from collections import defaultdict

from django.db import connection, transaction
from django.utils import timezone

from bronze.models import Snapshot

from . import packs, periods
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
from .properties import USED_IN_CALCULATIONS, defaults
from .read import MappingError, read_rows

logger = logging.getLogger(__name__)

# Raise this when a change to the calculations should redo everything.
ENRICH_VERSION = 4
BASES = ("real", "cash")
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
# Checked corrections are the same for everyone, so a personal copy keeps the shared ones.
RECALCULATED = tuple(name for name in WRITTEN if name != "reported_corrections")
CORRECTED = ("value", "numerator", "denominator")


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def owned_edits():
    return IndicatorEdit.objects.exclude(owner=None).order_by("owner", "code")


def current_keys() -> dict[str, str]:
    """Change whenever the mapped data, or someone's edits, change."""
    builds = [
        Build.objects.filter(source=source, ok=True).values_list("pk", flat=True).first()
        for source in SOURCES
    ]
    edits = list(owned_edits().values_list("owner", "code", "values"))
    data = [ENRICH_VERSION, builds, period_rules()]
    return {"data_key": digest(data), "edits_key": digest(edits)}


def period_rules() -> dict:
    """The LGBF pack's rules for the period each indicator's years really cover."""
    pack = packs.current("lgbf_real")
    return (pack or {}).get("periods", {})


def add_periods(rows: list[dict], code: str, rules: dict) -> None:
    """The period each row really covers, from its LGBF year (periods.py)."""
    stated = IndicatorMetadata.objects.filter(code=code).values_list("reporting_period", flat=True)
    stated_period = stated.first() or ""
    for row in rows:
        row["period"], row["period_kind"], row["period_basis"] = periods.label(
            code, row["year"], rules, stated_period
        )


def layer_key(owner) -> str:
    """Changes whenever this person's silver layer does."""
    edits = list(owned_edits().filter(owner=owner).values_list("code", "values"))
    return digest([current_keys()["data_key"], edits])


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
    for snapshot in Snapshot.objects.filter(source=CORRECTIONS).order_by("ingested_at"):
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


def enrich_shared(code: str, corrections: dict, rules: dict | None = None) -> int:
    """Calculate one indicator with its starting properties. Call inside a transaction."""
    indicator = Indicator.objects.create(code=code, **defaults(code))
    rules = period_rules() if rules is None else rules
    count = 0
    for basis in BASES:
        rows = IndicatorValue.objects.filter(owner=None, code=code, price_basis=basis)
        results, averages = calculate(list(rows.values(*INPUTS)), indicator)
        add_periods(results, code, rules)
        add_periods(averages, code, rules)
        for row in results:
            checked = check_corrections(
                row["value"],
                row["amendments"],
                corrections.get((row["local_authority"], row["year"]), []),
                basis,
            )
            row["reported_corrections"] = json.dumps(checked) if checked else None
            found = row.get("rank_amendments")
            row["rank_amendments"] = json.dumps(found) if found else None
        update_rows(results)
        add_averages(averages, code=code, price_basis=basis)
        count += len(results)
    return count


def enrich_own(edit: IndicatorEdit) -> None:
    """Give someone their own version of an indicator they edited. Call in a transaction."""
    code, owner = edit.code, edit.owner
    start = defaults(code)
    # Ignore edits to properties that no longer exist.
    edited = {name: value for name, value in edit.values.items() if name in start}
    own_figures = any(edited.get(name, start[name]) != start[name] for name in USED_IN_CALCULATIONS)
    indicator = Indicator.objects.create(
        owner=owner,
        code=code,
        edited=sorted(edited),
        own_figures=own_figures,
        **{**start, **edited},
    )
    if not own_figures:
        return
    for basis in BASES:
        stored = IndicatorValue.objects.filter(owner=None, code=code, price_basis=basis)
        items = {item.pk: item for item in stored}
        inputs = [{name: getattr(item, name) for name in INPUTS} for item in items.values()]
        results, averages = calculate(inputs, indicator)
        rules = period_rules()
        add_periods(results, code, rules)
        add_periods(averages, code, rules)
        for row in results:
            for name in RECALCULATED:
                setattr(items[row["pk"]], name, row[name])
        for item in items.values():
            item.pk, item.owner = None, owner
        IndicatorValue.objects.bulk_create(items.values(), batch_size=500)
        add_averages(averages, owner=owner, code=code, price_basis=basis)


def add_averages(averages: list[dict], **shared) -> None:
    IndicatorAverage.objects.bulk_create(
        [IndicatorAverage(**shared, **row) for row in averages], batch_size=500
    )


def record(row_count: int) -> Enrichment:
    return Enrichment.objects.create(built_at=timezone.now(), row_count=row_count, **current_keys())


def enrich_stale() -> Enrichment | None:
    """Recalculate everything, for everyone, if the mapped data or the edits changed."""
    if is_current() or not IndicatorValue.objects.exists():
        return None
    with transaction.atomic():
        codes, corrections = known_codes(), read_corrections()
        Indicator.objects.all().delete()
        IndicatorAverage.objects.all().delete()
        IndicatorValue.objects.exclude(owner=None).delete()
        rules = period_rules()
        count = sum(enrich_shared(code, corrections.get(code, {}), rules) for code in codes)
        for edit in owned_edits().filter(code__in=codes):
            enrich_own(edit)
        result = record(count)
    logger.info("Silver: %s indicators, %s rows calculated", len(codes), count)
    return result


def save_edits(owner, edits: dict[str, dict]) -> None:
    """Store someone's edits, by indicator, and recalculate those just for them."""
    with transaction.atomic():
        was_current = is_current()
        for code, values in edits.items():
            for model in (Indicator, IndicatorAverage, IndicatorValue):
                model.objects.filter(owner=owner, code=code).delete()
            if values:
                edit, _ = IndicatorEdit.objects.update_or_create(
                    owner=owner, code=code, defaults={"values": values}
                )
                enrich_own(edit)
            else:
                IndicatorEdit.objects.filter(owner=owner, code=code).delete()
        if was_current:  # otherwise the scheduler still has everything else to do
            record(IndicatorValue.objects.filter(owner=None).exclude(value=None).count())


def claim_edits(owner) -> None:
    """Hand the edits made before accounts existed to the first account."""
    known = set(known_codes())
    for edit in list(IndicatorEdit.objects.filter(owner=None)):
        if edit.code in known:
            save_edits(owner, {edit.code: edit.values})
            edit.delete()
        else:
            IndicatorEdit.objects.filter(pk=edit.pk).update(owner=owner)
