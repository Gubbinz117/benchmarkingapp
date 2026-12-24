"""Build each source table from its saved files, by its source's rule pack (`tidy.py`).

A table is rebuilt when one of its files has a new version or its rules change. It's read
outside the transaction and replaced whole, or not at all: a file that can't be read, or that
fails the checks (lost councils, periods or measures, missing columns, unknown breakdowns,
a much smaller table), is held back with the last good figures kept until an administrator
accepts it. One table never stops another, or the app.
"""

import gzip
import hashlib
import json
import logging
import re

from django.db import transaction
from django.utils import timezone

from bronze.models import Snapshot

from . import packs, tidy
from .models import Acceptance, Build, SourceRevision, SourceTable, SourceValue

logger = logging.getLogger(__name__)

SHOWN = 8
# Raise when tidy.py or this module reads files differently, so every table is read again.
# 2: line breaks inside quoted CSV cells, and NULL as no figure.
VERSION = 3
BASE_ENGINE = 12  # the engine every table's fingerprint held in 0.9.8: never change it
SHRINK = 0.8  # a version with fewer values than this share of the last is held back


def rules_hash(pack: dict, key: str) -> str:
    """What a table's build depends on: its own rules, the spellings, the engine and the reading.

    The engine is the one the pack needs, from 12 up: a newer engine rebuilds only the packs that
    use it (raising packs.ENGINE alone rebuilt every table, millions of rows, in 0.9.8). When the
    reading of older packs changes, raise VERSION instead."""
    engine = max(pack.get("engine", 0) if isinstance(pack.get("engine"), int) else 0, BASE_ENGINE)
    parts = {"table": pack["tables"][key], "councils": pack["councils"], "engine": engine,
             "version": VERSION}  # fmt: skip
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def newest(spec: dict) -> list[Snapshot] | None:
    """The newest saved version of each of a table's files, or None if one isn't saved yet."""
    if "family" in spec:
        # Engine 11: each name in `files` is a family of files saved a period each (`swf_202603`).
        # "each" reads every one in the range, its period from its key; "newest" the newest.
        family, found = spec["family"], []
        for key in spec["files"]:
            keys = sorted(
                k
                for k in set(
                    Snapshot.objects.filter(
                        source__regex=rf"^{re.escape(key)}_(19|20)[0-9]{{2}}([0-9]{{2}})?$"
                    ).values_list("source", flat=True)
                )  # fmt: skip
                if tidy.in_range(k[len(key) + 1 :], family)
            )
            if not keys:
                return None
            keys = keys if family["read"] == "each" else keys[-1:]
            found += [Snapshot.objects.filter(source=k).first() for k in keys]
        return found
    found = [Snapshot.objects.filter(source=key).first() for key in spec["files"]]
    return None if any(item is None for item in found) else found


def engine_of(pack: dict) -> int:
    """The engine a pack needs, for the reader: older packs keep the reading they were made for."""
    engine = pack.get("engine")
    return engine if isinstance(engine, int) and engine > 0 else 1


def read(spec: dict, snapshots: list[Snapshot], councils: dict, engine: int = 0) -> tidy.Reading:
    """Every file of a table read and put together. Two figures for the same thing is an error."""
    whole, seen = tidy.Reading(), set()
    for snapshot in snapshots:
        content = gzip.decompress(snapshot.original.content)
        part = tidy.read(content, snapshot.encoding, spec, councils, snapshot.source, engine)
        for value in part.values:
            if value.key in seen:
                raise tidy.ReadError(
                    f"Two files give {value.area}, {value.period}, {value.measure}"
                )
            seen.add(value.key)
        whole.values += part.values
        whole.unknown_columns += [c for c in part.unknown_columns if c not in whole.unknown_columns]
        for dim, values in part.unknown_values.items():
            whole.unknown_values[dim] = sorted(set(whole.unknown_values.get(dim, [])) | set(values))
        whole.problems += part.problems
    return whole


def some(items) -> list[str]:
    items = list(items)
    return items[:SHOWN] + ([f"and {len(items) - SHOWN} more"] if len(items) > SHOWN else [])


def lost(table: SourceTable | None, values: list[tidy.Value]) -> list[str]:
    """Councils, periods and measures with figures now that this version would remove."""
    if table is None:
        return []
    held = SourceValue.objects.filter(table=table)
    found = []
    for name, label, kinds in (("area", "council", ("council",)), ("period", "period", None),
                               ("measure", "measure", None)):  # fmt: skip
        rows = held.filter(area_type__in=kinds) if kinds else held
        before = set(rows.values_list(name, flat=True).distinct())
        after = {getattr(v, name) for v in values if not kinds or v.area_type in kinds}
        found += [f"No longer there: {label} {item}" for item in sorted(before - after)]
    if table.row_count and len(values) < SHRINK * table.row_count:
        found.append(f"Only {len(values):,} figures, where there were {table.row_count:,}")
    return found


def catalogue(source: str, key: str, spec: dict, number: int) -> dict:
    """What the table holds, for the data map and the API."""
    titles = spec.get("measure_titles", {})
    measures = {}
    for column, item in spec["measures"].items():
        measure = item.get("measure", column)
        measures.setdefault(
            measure,
            {"title": titles.get(measure, item["title"]), "unit": item.get("unit", "count")},
        )
    dims = {
        dim: {"title": item["title"], "values": list(item.get("values", {})),
              "totals": item.get("totals", []), "first": item.get("first", "")}
        for dim, item in spec.get("dims", {}).items()
    }  # fmt: skip
    if spec.get("each_row"):
        dims["line"] = {"title": "Line in the file", "values": [], "totals": []}
    return {
        "source": source,
        "title": spec["title"],
        "about": spec["about"],
        "dims": dims,
        "measures": measures,
        "period_kind": next(
            (
                spec[way]["kind"]
                for way in ("period", "period_of_file", "periods_across")
                if way in spec
            ),
            "",
        ),  # fmt: skip
        "lgbf_year": spec.get("lgbf_year", "same"),
        "pack_number": number,
    }


def revisions(old: dict, values) -> list[tuple]:
    """(key, before, after) for each figure a new reading changed: `old` is {key: figure} from
    the table as it was. Rounding alone isn't a revision (amendments.same), nor is a new figure
    where there was none; a figure that's gone is (after None) only if its line is still read."""
    from .amendments import same

    found, kept = [], set()
    for value in values:
        key = value_key(value.area, value.period, value.measure, value.dims)
        kept.add(key)
        before = old.get(key)
        if before is None:
            continue
        if value.value is None:
            if not value.flag:  # a line left blank by a later version without saying why
                continue
            found.append((key, before, None))
        elif not same(before, value.value):
            found.append((key, before, value.value))
    return found


def value_key(area, period, measure, dims) -> tuple:
    return (area, period, measure, json.dumps(dims or {}, sort_keys=True))


def build_table(
    source: str, key: str, pack: dict, number: int, force: bool = False
) -> Build | None:
    spec, name = pack["tables"][key], f"{source}.{key}"
    snapshots = newest(spec)
    if snapshots is None:
        return None
    rules, last = rules_hash(pack, key), Build.objects.filter(source=name).first()
    newest_id = max(s.pk for s in snapshots)
    if not force and last and last.mapping_hash == rules and last.saved_up_to == newest_id:
        return None
    record = Build(
        source=name, snapshot=max(snapshots, key=lambda s: s.pk), mapping_hash=rules,
        built_at=timezone.now(), ok=True, saved_up_to=newest_id,
    )  # fmt: skip
    table = SourceTable.objects.filter(key=name).first()
    reading = None
    try:
        reading = read(spec, snapshots, pack["councils"], engine_of(pack))
        record.new_columns = reading.unknown_columns[:50]
        unknown = [f"Unknown {dim}: {', '.join(v[:40] for v in values[:5])}"
                   for dim, values in reading.unknown_values.items()]  # fmt: skip
        problems = some(reading.problems) + some(unknown) + some(lost(table, reading.values))
        if not reading.values:
            problems.append("No figures found")
        if problems:
            accepted = Acceptance.objects.filter(
                source=name, snapshot=record.snapshot, mapping_hash=rules
            ).first()
            if accepted is None:
                record.ok, record.problems = False, problems
                record.error = "Held back by the checks. Any figures already loaded stay."
            else:
                record.accepted_by, record.warnings = accepted.accepted_by, problems
        if record.new_columns:
            record.warnings = record.warnings + [
                f"Columns the rules don't know, left out: {', '.join(record.new_columns[:10])}"
            ]
    except Exception as error:
        logger.exception("Source table %s: couldn't read it", name)
        record.ok = False
        detail = str(error)[:300] if isinstance(error, tidy.ReadError) else type(error).__name__
        record.error = f"It couldn't be read ({detail}). Any figures already loaded stay."
    with transaction.atomic():
        if record.ok:
            fields = catalogue(source, key, spec, number)
            loaded = Build.objects.filter(source=name, ok=True).first()  # what's in the table
            changed = (
                loaded is not None
                and loaded.mapping_hash == rules  # new rules read differently: not a revision
                and loaded.saved_up_to
                and loaded.saved_up_to != newest_id
            )  # a new version of a file
            table, _ = SourceTable.objects.update_or_create(key=name, defaults=fields)
            if changed:
                record_revisions(table, reading.values, record.built_at, record.snapshot)
            SourceValue.objects.filter(table=table).delete()
            SourceValue.objects.bulk_create(
                (SourceValue(table=table, area=v.area, area_type=v.area_type,
                             area_code=v.area_code, period=v.period, lgbf_year=v.year,
                             measure=v.measure, dims=v.dims, value=v.value, text=v.text,
                             flag=v.flag) for v in reading.values),
                batch_size=5000,
            )  # fmt: skip
            table.row_count, table.built_at = len(reading.values), record.built_at
            table.save(update_fields=["row_count", "built_at"])
            record.row_count = len(reading.values)
        record.save()
    if not record.ok:
        from .build import tell_admins

        tell_admins(record, f"{source.upper()}: a file needs a look", "Loaded figures stay.")
    logger.log(
        logging.INFO if record.ok else logging.ERROR,
        "Source table %s: %s values %s %s",
        name, record.row_count, record.error, record.problems,
    )  # fmt: skip
    return record


def record_revisions(table, values, found_at, snapshot) -> int:
    old = {
        value_key(area, period, measure, dims): figure
        for area, period, measure, dims, figure in SourceValue.objects.filter(table=table)
        .exclude(value=None)
        .values_list("area", "period", "measure", "dims", "value")
        .iterator(chunk_size=5000)
    }
    found = revisions(old, values)
    SourceRevision.objects.bulk_create(
        (SourceRevision(table=table, area=key[0], period=key[1], measure=key[2],
                        dims=json.loads(key[3]), before=before, after=after,
                        found_at=found_at, snapshot=snapshot) for key, before, after in found),
        batch_size=5000,
    )  # fmt: skip
    return len(found)


def build_all(only: str = "") -> list[Build]:
    """Build every table whose files or rules changed. `only` (source.table) builds one anyway."""
    done = []
    for source in packs.TABLES:
        try:
            active = packs.active_pack(source)
        except Exception:
            logger.exception("%s: couldn't get its rule pack", source)
            continue
        if active is None:
            continue
        for key in active.content["tables"]:
            name = f"{source}.{key}"
            if only and name != only:
                continue
            try:
                if record := build_table(source, key, active.content, active.number, bool(only)):
                    done.append(record)
            except Exception:
                logger.exception("Source table %s: build failed", name)
        if done:
            from . import rebuilds

            rebuilds.run(source)
    return done


def changes(pack: dict) -> tuple[str, list[str]]:
    """What a new pack would do: (why it can't be used, what it changes to loaded figures)."""
    moved = gone = 0
    for key, spec in pack["tables"].items():
        snapshots = newest(spec)
        if snapshots is None:
            continue
        try:
            reading = read(spec, snapshots, pack["councils"], engine_of(pack))
        except tidy.ReadError as error:
            return f"It can't read {spec['title']}: {error}", []
        table = SourceTable.objects.filter(key=f"{pack['source']}.{key}").first()
        if table is None:
            continue
        now = {v.key: (v.value, v.text) for v in reading.values}
        for row in SourceValue.objects.filter(table=table).iterator(chunk_size=5000):
            found = now.get((row.area, row.period, row.measure, tuple(sorted(row.dims.items()))))
            if found is None:
                gone += 1
            elif found != (row.value, row.text):
                moved += 1
    if moved or gone:
        return "", [f"{moved:,} figures would change and {gone:,} would go."]
    return "", []


def find_past_revisions(source: str, key: str, pack: dict) -> int:
    """Revisions already in the saved versions: each file's version before its newest, read by
    today's rules and compared with the table. Only for a table with none recorded yet, as the
    rebuilds record them from then on. A version the rules can't read is passed over."""
    from .models import SourceTable

    spec, name = pack["tables"][key], f"{source}.{key}"
    table = SourceTable.objects.filter(key=name).first()
    snapshots = newest(spec)
    if table is None or not snapshots or table.revisions.exists():
        return 0
    current = [
        tidy.Value(area=area, area_type="", area_code="", period=period, year="",
                   measure=measure, dims=dims, value=value, text="", flag=flag)
        for area, period, measure, dims, value, flag in table.values.values_list(
            "area", "period", "measure", "dims", "value", "flag"
        ).iterator(chunk_size=5000)
    ]  # fmt: skip
    for snapshot in snapshots:
        before = snapshot.older().last()
        if before is None:
            continue
        try:
            reading = read(spec, [before], pack["councils"], engine_of(pack))
        except Exception as error:  # an older layout: today's rules don't read it
            logger.info(
                "%s: the version before %s can't be read by today's rules: %s: %s",
                name, snapshot, type(error).__name__, str(error)[:300],
            )  # fmt: skip
            continue
        old = {
            value_key(v.area, v.period, v.measure, v.dims): v.value
            for v in reading.values
            if v.value is not None
        }
        found = revisions(old, current)
        SourceRevision.objects.bulk_create(
            (SourceRevision(table=table, area=k[0], period=k[1], measure=k[2],
                            dims=json.loads(k[3]), before=b, after=a,
                            found_at=snapshot.ingested_at, snapshot=snapshot)
             for k, b, a in found),
            batch_size=5000,
        )  # fmt: skip
    return table.revisions.count()


def find_all_past_revisions() -> int:
    """find_past_revisions for every table, once for each newest set of files."""
    from django.core.cache import cache

    found = 0
    for source in packs.TABLES:
        try:
            active = packs.active_pack(source)
        except Exception:
            logger.exception("%s: couldn't get its rule pack to look for past revisions", source)
            continue
        if active is None:
            continue
        for key, spec in active.content["tables"].items():
            snapshots = newest(spec)
            if not snapshots:
                continue
            marker = f"past-revisions:{source}.{key}:{max(s.pk for s in snapshots)}"
            if cache.get(marker):
                continue
            try:
                found += find_past_revisions(source, key, active.content)
            except Exception:
                logger.exception(
                    "Source table %s.%s: couldn't look for past revisions", source, key
                )
            cache.set(marker, True, None)
    return found
