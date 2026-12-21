"""Load council spending: one tidy row for each council, year, service and line.

Each LFR workbook is built by itself from its saved versions, read by the LFR rule pack
(see lfr.py), and replaces only its own rows. `Build` records each attempt under the
workbook's key, such as lfr_2024-25_05. A workbook that fails its checks is held back and
the figures already loaded stay, until an administrator accepts it.
"""

import gzip
import hashlib
import logging
from collections import defaultdict

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from bronze.models import Snapshot

from . import cost_checks, lfr, packs, prices, review
from .amendments import History, same
from .models import Acceptance, Build, CouncilSpending

logger = logging.getLogger(__name__)

# Raise this when a change to the reading or the table should redo everything.
VERSION = 1
TRACK = ("amount",)
UNITS = {"thousand": "£000", "pounds": "£", "count": "Number"}
SHOWN = 8  # problems of one kind


def key_of(row: CouncilSpending) -> tuple[str, str, str]:
    return row.local_authority, row.service_code, row.measure_code


def rules_hash(pack: dict) -> str:
    return hashlib.sha256(f"{VERSION} {packs.pack_hash(pack)}".encode()).hexdigest()


def current_pack() -> dict | None:
    """The rules in use: the published ones, with this install's own choices of names."""
    pack = review.published()
    return review.effective(pack) if pack else None


def last_builds() -> dict[str, Build]:
    """The last attempt at each workbook, by its key."""
    found = Build.objects.filter(source__startswith="lfr_").order_by()
    newest = found.values("source").annotate(newest=Max("pk")).values_list("newest", flat=True)
    return {item.source: item for item in Build.objects.filter(pk__in=list(newest))}


def versions() -> dict[str, list[Snapshot]]:
    """Every saved version of each workbook, newest first."""
    found = defaultdict(list)
    for snapshot in Snapshot.objects.filter(source__startswith="lfr_"):
        found[snapshot.source].append(snapshot)
    return found


def is_current(last: Build, saved: list[Snapshot], rules: str) -> bool:
    """Whether a build used the newest version, these rules and every earlier version."""
    known = last.saved_up_to or last.snapshot_id
    return (
        (last.snapshot_id, last.mapping_hash) == (saved[0].pk, rules)
        # Shared history can add earlier versions later (bronze/history.py).
        and all(version.pk <= known for version in saved)
    )


def build_spending(only: str = "") -> list[Build]:
    """Build every workbook whose newest version or rules changed. `only` builds one anyway."""
    prices.refresh()
    if rules := review.published():
        review.settle_waiting(rules)
    pack = current_pack()
    if pack is None:
        return []
    rules, builds = rules_hash(pack), last_builds()
    done = []
    for source, saved in sorted(versions().items()):
        snapshot = saved[0]
        last = builds.get(source)
        if only and source != only:
            continue
        if not only and last and is_current(last, saved, rules):
            continue
        covered = source.split("_", 2)[2] in pack["returns"] and snapshot.encoding == "xlsx"
        if covered or last:  # `last`: older rules may have loaded it, and these don't cover it
            done.append(build(snapshot, pack, covered))
    cost_checks.run(pack["costs"], rules)
    return done


def rows_of(source: str, reading: lfr.Reading, pack: dict) -> dict[tuple, CouncilSpending]:
    """The rows for one workbook. Something that's zero for every council is left out."""
    _, year, code = source.split("_", 2)
    rules = lfr.Rules(pack, code)
    used = {key[1:] for key, item in reading.amounts.items() if item.value or item.comparable}
    breaks = [item for item in pack["breaks"] if item["return"] == code]

    def break_year(service, line):
        return max(
            (
                item["year"]
                for item in breaks
                if item.get("service", service) == service and item.get("line", line) == line
            ),
            default="",
        )

    def is_total(spec):
        return bool(spec.get("total_of") or spec.get("sum_of"))

    shared = {
        (service, line): {
            "workbook": source,
            "year": year,
            "service_area": rules.spec["title"],
            "service_code": service,
            "service": rules.services[service]["title"],
            "measure_code": line,
            "measure": rules.lines[line]["title"],
            "unit": UNITS[rules.lines[line].get("unit", "thousand")],
            "service_is_total": is_total(rules.services[service]),
            "measure_is_total": is_total(rules.lines[line]),
            "break_year": break_year(service, line),
        }
        for service, line in used
    }
    return {
        (council, service, line): CouncilSpending(
            local_authority=council,
            amount=float(item.value),
            comparable_amount=float(item.comparable),
            **shared[service, line],
        )
        for (council, service, line), item in reading.amounts.items()
        if (service, line) in used
    }


def read_version(snapshot: Snapshot, pack: dict) -> lfr.Reading:
    _, year, code = snapshot.source.split("_", 2)
    content = gzip.decompress(snapshot.original.content)
    return lfr.read(content, code, year, pack, lfr.council_names(pack))


def some(items: list[str]) -> list[str]:
    more = len(items) - SHOWN
    return items[:SHOWN] + ([f"And {more} more like these."] if more > 0 else [])


def lost(source: str, items: dict) -> list[str]:
    """Services and lines with figures now that this version would remove."""
    held = CouncilSpending.objects.filter(workbook=source).exclude(amount=0)
    before = {
        (row["service_code"], row["measure_code"]): f"{row['service']}, {row['measure']}"
        for row in held.values("service_code", "measure_code", "service", "measure").distinct()
    }
    gone = sorted(before.keys() - {key[1:] for key in items})
    return [f"No longer there: {before[key]}" for key in gone]


def year_before(source: str) -> set[tuple[str, str]]:
    """The services and lines with figures in this return's last loaded year before this one."""
    _, year, code = source.split("_", 2)
    rows = CouncilSpending.objects.filter(workbook__endswith=f"_{code}", year__lt=year)
    last = rows.aggregate(last=Max("year"))["last"]
    rows = rows.filter(year=last).order_by()
    return set(rows.values_list("service_code", "measure_code").distinct())


def gaps(reading: lfr.Reading, pack: dict, code: str, before: set[tuple[str, str]]) -> list[str]:
    """What the LGBF's costs need that last year had and this year lacks, if names are unknown.

    Loading it would show a cost that looks whole but isn't. Without unknown names, the form
    just stopped asking.
    """
    if not reading.unknown:
        return []
    rules, now = lfr.Rules(pack, code), {key[1:] for key in reading.amounts}
    missing = defaultdict(list)
    for indicator, terms in pack["costs"].items():
        for term in terms:
            pair = term["service"], term["line"]
            if term["return"] == code and pair in before - now:
                missing[pair].append(indicator)
    return [
        f"{', '.join(dict.fromkeys(codes))} needs {rules.services[service]['title']}, "
        f"{rules.lines[line]['title']}. It may have a new name: see what wasn't recognised"
        for (service, line), codes in missing.items()
    ]


def history_of(snapshot: Snapshot, pack: dict) -> History:
    """What earlier versions said, always read again so new rules apply to them too."""
    history = History(TRACK)
    for version in snapshot.older():
        try:
            items = rows_of(version.source, read_version(version, pack), pack)
        except Exception:
            logger.exception("Spending: skipped %s in the history", version)
            continue
        history.add_version(items, version.ingested_at)
    return history


def build(snapshot: Snapshot, pack: dict, covered: bool = True) -> Build:
    """Replace one workbook's rows, or keep them if it can't be read or fails its checks."""
    source, rules = snapshot.source, rules_hash(pack)
    record = Build(
        source=source,
        snapshot=snapshot,
        mapping_hash=rules,
        built_at=timezone.now(),
        ok=True,
        saved_up_to=Snapshot.objects.filter(source=source).aggregate(m=Max("pk"))["m"],
    )
    reading = None
    items, factor = {}, prices.factors().get(source.split("_", 2)[1])
    # Read before the transaction: it takes a second or more, and others may be saving.
    try:
        if covered:
            reading = read_version(snapshot, pack)
            items = rows_of(source, reading, pack)
            history = history_of(snapshot, pack)
            record.withdrawn_rows = len(history.figures.keys() - items.keys())
            record.amended_rows = history.add_version(items, snapshot.ingested_at)
            for key, item in items.items():
                item.amendments = history.amendments.get(key)
                prices.set_real(item, factor)
            record.warnings = some(
                [
                    f"Not recognised, so left out: {name} ({count} figures)"
                    for (_, name), count in reading.unknown.items()
                ]
            )
            _, year, code = source.split("_", 2)
            faults = lfr.check(reading, pack, code, year)
            gone = gaps(reading, pack, code, year_before(source))
            problems = (
                some(reading.problems) + some(faults) + some(lost(source, items)) + some(gone)
            )
            if problems:
                accepted = Acceptance.objects.filter(
                    source=source, snapshot=snapshot, mapping_hash=rules
                ).first()
                if accepted is None:
                    record.ok, record.problems = False, problems
                    record.error = "Held back by the checks. Any figures already loaded stay."
                else:
                    record.accepted_by = accepted.accepted_by
                    record.warnings = problems + record.warnings
    except Exception:
        # One workbook must never stop the others, or the app.
        logger.exception("Spending: couldn't read %s", snapshot)
        record.ok, record.problems, record.warnings = False, [], []
        record.error = "It couldn't be read. Any figures already loaded stay."
    with transaction.atomic():
        if record.ok:
            CouncilSpending.objects.filter(workbook=source).delete()
            CouncilSpending.objects.bulk_create(items.values(), batch_size=2000)
            record.row_count = len(items)
        record.save()
    if reading:
        review.look(snapshot, pack, reading)
    if not record.ok:
        from .build import tell_admins

        tell_admins(record, "Council spending: a file needs a look", "Loaded figures stay.")
    elif reading and reading.unknown:
        from .build import tell_admins

        tell_admins(record, "Council spending: new names", "Some lines weren't recognised.")
    logger.log(
        logging.INFO if record.ok else logging.ERROR,
        "Spending %s: %s rows, amended %s, withdrawn %s, warnings %s %s %s",
        source,
        record.row_count,
        record.amended_rows,
        record.withdrawn_rows,
        record.warnings,
        record.error,
        record.problems,
    )
    return record


def changes(pack: dict) -> tuple[str, list[str]]:
    """What a new pack would do to loaded figures: (why it can't be used, what it changes)."""
    builds = last_builds()
    moved = gone = 0
    for source, reading in lfr.saved(pack):
        last = builds.get(source)
        # A file already held back, or accepted with its faults, isn't the new rules' fault.
        if reading.problems and (last is None or (last.ok and not last.accepted_by)):
            return reading.problems[0], []
        items = rows_of(source, reading, pack)
        for row in CouncilSpending.objects.filter(workbook=source).iterator():
            now = items.get(key_of(row))
            if now is None:
                gone += bool(row.amount)
            else:
                moved += not all(
                    same(getattr(row, name), getattr(now, name))
                    for name in ("amount", "comparable_amount")
                )
    if moved or gone:
        return "", [f"Council spending: {moved:,} figures would change and {gone:,} would go."]
    return "", []


def key() -> str:
    """Changes whenever any spending figure might have."""
    last = Build.objects.filter(source__startswith="lfr_", ok=True).first()
    return str(last.pk) if last else ""


def costs(code: str) -> list[dict]:
    """The spending lines that make up an LGBF cost, by the rule pack, or an empty list."""
    pack = current_pack()
    return pack["costs"].get(code, []) if pack else []


def breakdown(code: str, council: str, basis: str = "cash", rates: dict | None = None) -> dict:
    """An indicator's cost for one council: what adds up to it, and each service in full.

    `rates` turns £000 into the indicator's own terms, such as £ per pupil: what to multiply
    each year's money by. A year without one is blank.
    """
    factors = prices.factors()
    pack, terms = current_pack(), costs(code)
    services = list(dict.fromkeys((term["return"], term["service"]) for term in terms))
    titles = {name: spec["title"] for name, spec in pack["returns"].items()}
    found: dict[tuple, dict[str, CouncilSpending]] = defaultdict(dict)
    rows = CouncilSpending.objects.filter(
        local_authority=council, service_code__in=[service for _, service in services]
    )
    for row in rows:
        name = row.workbook.split("_", 2)[2]
        found[name, row.service_code, row.measure_code][row.year] = row
    wanted = {found_key for found_key in found if found_key[:2] in services}
    years = sorted({year for name in wanted for year in found[name]}, reverse=True)

    def amounts(name):
        return [value(found[name].get(year)) for year in years]

    def value(row):
        """The figure to show, with what it was before an amendment."""
        if row is None:
            return None
        amount = row.amount if basis == "cash" else row.real_amount
        was = row.amendments[-1]["changes"]["amount"]["from"] if row.amendments else None
        if was is not None and basis == "real" and row.unit != prices.COUNT:
            was = was * factors[row.year] if row.year in factors else None
        if rates is not None and row.unit == UNITS["thousand"]:
            rate = rates.get(row.year)
            amount, was = (
                None if rate is None or item is None else item * rate for item in (amount, was)
            )
        return {"value": amount, "was": was}

    parts, sums = [], [0.0] * len(years)
    for term in terms:
        name = term["return"], term["service"], term["line"]
        if name not in found:
            continue
        cells = [
            None if cell is None or cell["value"] is None else term["sign"] * cell["value"]
            for cell in amounts(name)
        ]
        sums = [total + (cell or 0) for total, cell in zip(sums, cells, strict=True)]
        spec = lfr.Rules(pack, term["return"])
        title = f"{spec.services[term['service']]['title']}: {spec.lines[term['line']]['title']}"
        parts.append({"title": title, "minus": term["sign"] < 0, "cells": cells})
    detail = []
    for name, service in services:
        spec = lfr.Rules(pack, name)
        lines = [
            {
                "title": line["title"],
                "unit": UNITS[line.get("unit", "thousand")],
                "total": bool(line.get("total_of")),
                "break": next((r.break_year for r in found[name, service, key_].values()), ""),
                "cells": amounts((name, service, key_)),
            }
            for key_, line in spec.lines.items()
            if (name, service, key_) in found
        ]
        if lines:
            title = spec.services[service]["title"]
            detail.append({"title": title, "area": titles[name], "lines": lines})
    # Without a factor or a rate there's no figure, which isn't the same as nothing spent.
    known = set(years)
    if basis == "real":
        known &= factors.keys()
    if rates is not None:
        known &= rates.keys()
    sums = [total if year in known else None for year, total in zip(years, sums, strict=True)]
    # A form that stopped asking isn't a cost of nothing either.
    asked = [any(part["cells"][at] is not None for part in parts) for at in range(len(years))]
    sums = [total if there else None for there, total in zip(asked, sums, strict=True)]
    forms = [pack["returns"][name] for name in dict.fromkeys(name for name, _ in services)]
    caveats = [form["caveat"] for form in forms if "caveat" in form]
    return {"years": years, "parts": parts, "sums": sums, "detail": detail, "caveats": caveats}
