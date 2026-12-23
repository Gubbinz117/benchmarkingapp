"""The council pages: one council's figures from every source, over a range of years, beside
what it's compared with (Scotland, its family group, people's own groups, chosen councils).

The user's chosen layout (2026-12-21, "council first"): years are a range shown as time series,
never one year at a time. Topics are the LGBF's service areas, council spending and the other
sources. The LGBF's figures are shown as it published them, beside its own Scotland and family
group figures; medians we work out say what they're the median of.
"""

import hashlib
from urllib.parse import urlencode

from django.core.cache import cache
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from core.linechart import line_chart
from core.models import CouncilGroup

from . import areas, compare, layer, mismatches
from .flags import words as flag_words
from .formats import format_number
from .models import CouncilSpending, SourceTable, SourceValue
from .periods import shown
from .topics import short, topic_of

SCOTLAND = "Scotland"
ALL = "*"  # a breakdown's values added up

BASES = {"real": "Real terms", "cash": "Cash"}
YEARS = 10  # shown at first: the latest ten
MONTHS = 13  # a monthly table's every month, with no start chosen: a year apart
UNITS = {
    "thousand": "£ thousands",
    "pounds": "£",
    "percent": "%",
    "fraction": "%",
    "rate": "rate",
    "count": "count",
    "number": "",  # the measure's title says what it counts
    "tonnes": "tonnes",
    "millions": "£ millions",
}
MILLIONS = {"pounds": 1, "thousand": 1000}  # pounds in each unit
PER = {"total": "Total", "head": "Per person"}
FORMATS = {
    "percent": "#,##0.0",
    "fraction": "#,##0.0%",
    "thousand": "#,##0",
    "pounds": "#,##0",
    "count": "#,##0",
}


def known_councils() -> list[str]:
    return sorted(areas.councils())


@never_cache
def councils(request):
    """Their own council, or the first."""
    known = known_councils()
    name = request.user.council if request.user.council in known else known[0]
    query = request.META.get("QUERY_STRING", "")  # a link to a topic keeps it
    return redirect(reverse("council", args=[name]) + (f"?{query}" if query else ""))


def own_groups(user) -> dict:
    return {g.pk: (g.pk, g.name, g.councils) for g in CouncilGroup.objects.filter(owner=user)}


@never_cache
def council(request, name):
    known = known_councils()
    if name not in known:
        raise Http404("No such council")
    groups = own_groups(request.user)
    if "c" in request.GET:
        tokens = request.GET.getlist("with")
    else:
        tokens = request.session.get("council_with", ["scotland", "family"])
    tokens = tokens + request.GET.getlist("add")  # a group or council added from a list
    choice = compare.Choice.read(tokens, groups, set(known), name)
    request.session["council_with"] = choice.tokens()
    years = year_range(request)
    topics = topic_list(request.user)
    topic = request.GET.get("topic", "")
    if topic == "sources" and (key := request.GET.get("table")):  # an older link
        topic = slugify(topic_of(key))
    topic = topic if topic in dict(topics) else "overview"
    basis = request.GET.get("basis") or request.session.get("council_basis", "real")
    basis = basis if basis in BASES else "real"
    request.session["council_basis"] = basis
    per = request.GET.get("per") or request.session.get("council_per", "total")
    per = per if per in PER else "total"
    request.session["council_per"] = per
    state = {
        "topic": topic,
        "from": years["start"],
        "to": years["end"],
        "basis": basis,
        "per": per,
        "source": request.GET.get("source", ""),
        "with": choice.tokens(),
        "c": 1,
    }

    def link(**changes) -> str:
        found = {**state, **changes}
        return "?" + urlencode({k: v for k, v in found.items() if v not in (None, "")}, doseq=True)

    context = {
        "council": name,
        "councils": known,
        "topics": topics,
        "topic": topic,
        "years": years,
        "basis": basis,
        "bases": BASES,
        "choice": choice,
        "groups": groups.values(),
        "chips": chips(choice, groups, link),
        "link": link,
        "state": state,
        "addable": [c for c in known if c != name and c not in choice.councils],
        "is_mine": name == request.user.council,
        "add_groups": [g for g in groups.values() if g not in choice.groups],
    }
    if (key := request.GET.get("drill")) == "spending":
        return spending_drill(request, name, choice, basis, per)
    if key:
        return table_drill(request, name, key, choice, years)
    context["topic_links"] = [(key, title, link(topic=key)) for key, title in topics]
    context["basis_links"] = [(key, title, link(basis=key)) for key, title in BASES.items()]
    context["per_links"] = [(key, title, link(per=key)) for key, title in PER.items()]
    context["per"] = per
    context["council_links"] = [(c, reverse("council", args=[c]) + link()) for c in known]
    context["hidden"] = pairs({k: v for k, v in state.items() if k not in ("from", "to")})
    context["hidden_all"] = pairs(state)
    context["here"] = request.get_full_path()
    if topic == "overview":
        from core.views import council_results

        context["results"] = council_results(request.user, name)
        context.update(council_profile(request.user, name, context["results"]))
        query = link()
        for item in context["alike"]:
            item["href"] = reverse("council", args=[item["council"]]) + query
        wanted = [f"c{item['council']}" for item in context["alike"]]
        if wanted and not all(token in choice.tokens() for token in wanted):
            context["alike_compare"] = link(**{"with": [*choice.tokens(), *wanted]})
    elif topic == "spending":
        context.update(spending(request, name, choice, years, basis, per))
    else:
        title = dict(topics)[topic]
        found = lgbf_sections(request.user, name, title, choice, years, basis)
        for item in found:
            item |= {"source": "lgbf", "source_name": "Local Government Benchmarking Framework"}
        for table in topic_tables(title):
            if item := table_section(request, table, name, choice, years, per):
                found.append(item)
        # A filter by source, and each chart says which it's from (user's request).
        here = sorted({item["source"] for item in found}, key=lambda s: (s != "lgbf", s))
        source = request.GET.get("source", "")
        source = source if source in here else ""
        context["source_links"] = [("", f"All ({len(found)})", link(source=""), not source)] + [
            (key, short(key), link(source=key), key == source) for key in here
        ]
        context["sections"] = [i for i in found if not source or i["source"] == source]
        context["has_lgbf"] = any(i["source"] == "lgbf" for i in context["sections"])
        context["per_able"] = any(
            m.get("unit") in PER_HEAD_UNITS
            for table in topic_tables(title)
            if table.key != "nrs.population"
            for m in table.measures.values()
        )
    context["address"] = address(request, name, state, context.get("spend"))
    for item in context.get("sections", []):  # each card's own id, for a link to it
        item.setdefault("anchor", slugify(item.get("code") or item["title"]))
        query = urlencode({"download": item["anchor"]})
        item["download"] = f"{context['address']}&{query}&as="
    if wanted := request.GET.get("download"):  # a card's figures as a file (downloads.py)
        from django.conf import settings

        from . import downloads

        item = next((i for i in context.get("sections", []) if i["anchor"] == wanted), None)
        if item is None:
            raise Http404("No such card")
        page = context["address"] + "#" + wanted
        site = (
            settings.APP_URL.rstrip("/")
            if settings.APP_URL
            else request.build_absolute_uri("/")[:-1]
        )
        kind = "xlsx" if request.GET.get("as") == "xlsx" else "csv"
        return downloads.respond(item, name, site + page, kind)
    return render(request, "silver/council.html", context)


KEPT_ELSEWHERE = {
    "add",
    "open",
    "panel",
    "drill",
    "download",
    "as",
}  # added once, or the panel's own (drill.js)


def address(request, name: str, state: dict, spend: dict | None) -> str:
    """The whole address of what's shown, for deep links: choices remembered from before and each
    card's own filters, so a copied link opens the same view for someone else."""
    found = {k: v for k, v in state.items() if v not in (None, "")}
    if spend:
        found |= {"area": spend.get("area"), "service": spend.get("service")}
        found["measure"] = spend.get("measure")
    for key, values in request.GET.lists():
        if key not in found and key not in KEPT_ELSEWHERE:
            found[key] = values
    query = urlencode({k: v for k, v in found.items() if v not in (None, "")}, doseq=True)
    return reverse("council", args=[name]) + "?" + query


def council_profile(user, council: str, results: list[dict]) -> dict:
    """The overview's summary (user's picks): each figure's gap to its family group's median,
    its direction over three years and whether it's unusually far from the rest; then where
    the council is best and furthest behind in its group, and what moved most."""
    from . import profile

    codes = [item["indicator"].code for item in results]
    history: dict[str, list] = {}
    for code, year, value in (
        layer.values(user)
        .filter(local_authority=council, price_basis="real", code__in=codes)
        .order_by("code", "year")
        .values_list("code", "year", "value")
    ):
        history.setdefault(code, []).append((year, value))
    everyone: dict[str, list] = {}
    by_council: dict[str, dict[str, float]] = {}
    for code, area, value in (
        layer.values(user)
        .filter(price_basis="real", is_latest=True, code__in=codes)
        .exclude(value=None)
        .values_list("code", "local_authority", "value")
    ):
        everyone.setdefault(code, []).append(value)
        by_council.setdefault(code, {})[area] = value
    groups = {item["row"].family_group for item in results}
    medians = {
        (code, year, group): middle
        for code, year, group, middle in layer.averages(user)
        .filter(price_basis="real", group__in=groups, code__in=codes)
        .values_list("code", "year", "group", "value_median")
    }
    for item in results:
        indicator, row = item["indicator"], item["row"]
        percent = indicator.measure_type.casefold() == "percentage"
        scale = 100 if percent else 1
        points = percent or "pp" in indicator.change_format
        series = [(y, v * scale if v is not None else None) for y, v in history.get(row.code, [])]
        item["trend"] = profile.trend(series, indicator.aim, points)
        middle = medians.get((row.code, row.year, row.family_group))
        found = profile.gap(
            row.value * scale, middle * scale if middle is not None else None, indicator.aim, points
        )
        if found:
            if found["share"] is not None:
                found["text"] = format_number(abs(found["share"]), "0%")
            else:
                found["text"] = format_number(abs(found["difference"]), '0.0 "pp"')
            found["median"] = middle
        item["gap"] = found
        item["unusual"] = profile.unusual(row.value, everyone.get(row.code, []))
    ranked = [i for i in results if i["row"].family_rank and i["row"].family_count]
    ranked.sort(key=lambda i: i["row"].family_rank / i["row"].family_count)
    moved = [i for i in results if i["row"].previous_scot_rank_change]
    moved.sort(key=lambda i: -abs(i["row"].previous_scot_rank_change))
    return {
        "best": [i for i in ranked if i["row"].family_rank == 1][:6] or ranked[:5],
        "behind": [i for i in reversed(ranked) if i["row"].family_rank > 1][:6],
        "moved": moved[:6],
        "unusual_count": sum(1 for i in results if i["unusual"]),
        "alike": profile.alike(council, by_council),
        "alike_of": sum(1 for values in by_council.values() if council in values),
    }


def card_summary(series, labels, show, pattern, aim="", points=False) -> dict | None:
    """One line over a card: the council's latest figure, its gap to the family group's median
    (or Scotland's) and its direction since three periods before (`profile.py`). Better or worse
    only where the figure has an aim, as the LGBF's indicators do."""
    from . import profile

    own = next((s for s in series if s.kind == "council"), None)
    at = next(
        (n for n in range(len(labels) - 1, -1, -1) if own and own.values[n] is not None), None
    )
    if at is None:
        return None
    scale = 100 if "%" in pattern else 1  # LGBF percentages are fractions shown as %
    points = points or scale == 100
    value = own.values[at]
    found = {"value": show(value), "period": labels[at], "name": own.label}
    for kind, named in (("family", "the family group's median"), ("scotland", "Scotland's median")):
        middle = next((s for s in series if s.kind == kind and "median" in s.label), None)
        if middle and middle.values[at] is not None:
            gap = profile.gap(value * scale, middle.values[at] * scale, aim, points)
            if gap["share"] is not None:
                gap["text"] = format_number(abs(gap["share"]), "0%")
            else:
                gap["text"] = format_number(abs(gap["difference"]), '0.0 "pp"')
            found["gap"], found["against"] = gap, named
            break
    values = [
        (label, v * scale if v is not None else None)
        for label, v in zip(labels, own.values, strict=True)
    ]
    found["trend"] = profile.trend(values[: at + 1], aim, points)
    return found


def pairs(state: dict) -> list[tuple[str, str]]:
    """Hidden form fields that keep the page's other choices."""
    found = []
    for key, value in state.items():
        for item in value if isinstance(value, list) else [value]:
            if item not in (None, ""):
                found.append((key, item))
    return found


def year_range(request) -> dict:
    """From and to, as the first year of each: 2017 is 2017-18, or 2017 for calendar years."""
    options = list(range(1981, 2031))  # population from 1981, claimants from 1986
    found = {}
    for part in ("from", "to"):
        value = request.GET.get(part) or request.session.get(f"council_{part}")
        found[part] = int(value) if str(value).isdigit() and int(value) in options else None
    start, end = found["from"], found["to"]
    if start and end and start > end:
        start, end = end, start
    for part, value in (("from", start), ("to", end)):
        request.session[f"council_{part}"] = value
    return {
        "start": start,
        "end": end,
        # Every source: 2017 is the calendar year, or the split year that starts in it.
        "options": [(y, f"{y} (or {y}-{(y + 1) % 100:02d})") for y in options],
    }


def latest(keys: list, years: dict) -> list:
    """The keys in the range, or the latest ten if no start is set."""
    found = compare.within(sorted(keys), years["start"], years["end"])
    return found if years["start"] else found[-YEARS:]


def chips(choice, groups, link) -> list[dict]:
    """The comparisons, each a link that turns it on or off."""
    found = []
    for token, label in (("scotland", "Scotland"), ("family", "Family group")):
        on = token in choice.tokens()
        tokens = choice.without(token) if on else choice.tokens() + [token]
        found.append({"label": label, "on": on, "href": link(**{"with": tokens}), "kind": token})
    for pk, name, members in choice.groups:
        found.append(
            {
                "label": f"{name} ({len(members)})",
                "on": True,
                "kind": "group",
                "href": link(**{"with": choice.without(f"g{pk}")}),
            }
        )
    for name in choice.councils:
        found.append(
            {
                "label": name,
                "on": True,
                "kind": "other",
                "href": link(**{"with": choice.without(f"c{name}")}),
            }
        )
    return found


def topic_list(user) -> list[tuple[str, str]]:
    """Overview, then every topic any source has figures in, then council spending. The LGBF's
    service areas and the other sources' topics are one list: no source is set apart."""
    found = [("overview", "Overview")]
    names = set(layer.indicators(user).values_list("service_area", flat=True))
    keys = SourceTable.objects.values_list("key", flat=True)
    names |= {topic_of(key) for key in keys}
    found += [(slugify(name), name) for name in sorted(n for n in names if n)]
    found += [("spending", "Council spending")]
    return found


def section(
    title, labels, heads, series, show, pattern, axis=(None, None), band=(), band_label="",
    dashed=frozenset(), links=(), unit_note="", flags=None, **extra,
) -> dict:  # fmt: skip
    """One chart and its table. `heads` are the table's column headings, one per key. `links`,
    one per key, open a figure over time beside the other councils (`drill.py`). Each cell says
    on hover what it is and its unit (user's pick), and `flags`, one per series and key, give
    the source's symbols in plain words (`flags.py`)."""
    band = list(band)
    links = list(links) or [""] * len(heads)
    unit = f" ({unit_note})" if unit_note else ""

    def cell(s, n, v, link):
        flag = (flags or {}).get((s.label, n), "") if s.kind in ("council", "other") else ""
        shown_value = show(v) if v is not None else ""
        tip = f"{s.label}, {labels[n]}: {shown_value or 'no figure'}{unit}"
        if flag:
            tip += f". {flag[0].upper()}{flag[1:]}"
        return shown_value, link, tip, flag

    return {
        "title": title,
        "svg": line_chart(labels, series, show, pattern, title, axis, band, band_label, dashed),
        "heads": heads,
        "rows": [
            (
                s,
                [
                    cell(s, n, v, link)
                    for n, (v, link) in enumerate(zip(s.values, links, strict=True))
                ],
            )
            for s in series
        ],
        "head_links": list(zip(heads, links, strict=True)),
        "band_values": (band_label, band) if band else None,
        "band": (
            band_label,
            [f"{show(low)} to {show(high)}" if low is not None else "" for low, high in band],
        )
        if any(low is not None for low, _ in band)
        else None,
        "dashed": [heads[n][0] for n in sorted(dashed)],
        **extra,
    }


def lgbf_sections(user, council, service_area, choice, years, basis) -> list[dict]:
    indicators = list(layer.indicators(user).filter(service_area=service_area))
    indicators.sort(key=lambda i: (i.sort_code or i.code, i.code))
    codes = [i.code for i in indicators]
    rows = (
        layer.values(user)
        .filter(code__in=codes, price_basis=basis)
        .values_list(
            "code",
            "local_authority",
            "year",
            "value",
            "family_group",
            "period",
            "period_kind",
            "period_basis",
        )
    )
    by_code: dict[str, dict] = {
        code: {"figures": {}, "groups": {}, "periods": {}} for code in codes
    }
    ranges: dict[tuple, list] = {}
    for code, area, year, value, group, period, kind, known in rows:
        item = by_code[code]
        if value is not None:
            item["figures"][area, year] = value
            if group:
                ranges.setdefault((code, year, group), []).append(value)
        if area == council and group:
            item["groups"][year] = group  # its family group, which may change between years
        if area == council or year not in item["periods"]:
            item["periods"][year] = (period, kind, known)
    # Medians, not the LGBF's averages (user's request, 2026-12-21): the same ones the indicator
    # pages show, worked out by enrich.py from this person's own view of the figures.
    medians: dict[tuple, tuple] = {}
    for code, year, group, middle, count in (
        layer.averages(user)
        .filter(code__in=codes, price_basis=basis)
        .values_list("code", "year", "group", "value_median", "councils")
    ):
        medians[code, year, group] = (middle, count)
    differ = mismatches.every_note()
    shown_councils = [council, *choice.councils]
    found = []
    for indicator in indicators:
        item = by_code[indicator.code]
        keys = latest({year for _, year in item["figures"]}, years)
        if not keys:
            continue
        code = indicator.code
        scot = [medians.get((code, k, SCOTLAND), (None, 0)) for k in keys]
        scotland = (f"Scotland, {compare.of([n for _, n in scot])}", [v for v, _ in scot])
        latest_group = next((item["groups"][k] for k in reversed(keys) if k in item["groups"]), "")
        fam = [medians.get((code, k, item["groups"].get(k)), (None, 0)) for k in keys]
        family = (f"Family group {latest_group}, {compare.of([n for _, n in fam])}",
                  [v for v, _ in fam])  # fmt: skip
        series = compare.series(council, keys, item["figures"], choice, scotland, family)
        # The family group's lowest to highest, as in the condensed report (user's choice).
        band, band_label = [], ""
        if choice.family:
            for k in keys:
                found_in = ranges.get((code, k, item["groups"].get(k)), [])
                band.append((min(found_in), max(found_in)) if found_in else (None, None))
            band_label = f"Family group {latest_group}, lowest to highest"
        dashed_years = {part.strip() for part in (indicator.dashed_years or "").split(";")}
        dashed = {n for n, k in enumerate(keys) if k in dashed_years}
        labels, heads = [], []
        for key in keys:
            period, kind, known = item["periods"].get(key, ("", "", ""))
            label = shown(period, kind) if period else key
            labels.append(label)
            note = f"LGBF {key}" if label != key else ""
            note = "period not confirmed" if not known else note
            heads.append((label, note))
        pattern = indicator.number_format or "#,##0.##"

        def show(value, pattern=pattern):
            return format_number(value, pattern)

        found.append(
            section(
                indicator.title,
                labels,
                heads,
                series,
                show,
                pattern,
                (indicator.axis_min, indicator.axis_max),
                band=band,
                band_label=band_label,
                dashed=dashed,
                links=[
                    reverse("indicator-drill", args=[indicator.code])
                    + "?"
                    + urlencode({"council": council, "basis": basis, "period": key})
                    for key in keys
                ],
                code=indicator.code,
                sort_code=indicator.sort_code,
                differs=[
                    (name, label, text)
                    for name in shown_councils
                    for key, (label, _) in zip(keys, heads, strict=True)
                    for text in differ.get(indicator.code, {}).get((name, key), [])
                ],
                missing=series[0].values[-1] is None,
                summary=card_summary(series, labels, show, pattern, indicator.aim),
            )
        )
    return found


def population() -> dict[tuple[str, str], float]:
    """Each council's people, all ages, by LGBF year: mid-2024 for 2024-25, as the LGBF divides.
    Kept until NRS's table is built again: it holds every age, so it's long to read."""
    from .rebuilds import by_year

    def read():
        return by_year("nrs.population", "people", sex="Persons", age="All ages")

    built = SourceTable.objects.filter(key="nrs.population").values_list("built_at", flat=True)
    if not built or not built[0]:
        return read()  # not built by datasets.py: nothing to say when it changes
    return cache.get_or_set(f"population:{built[0].timestamp()}", read, 60 * 60 * 24 * 7)


PER_HEAD_UNITS = {"count", "number", "pounds", "thousand", "millions"}


def lgbf_year_of(period: str) -> str:
    """The LGBF year whose population divides a figure: the calendar year a period starts in,
    so 2024, 2024-25 and March 2024 all use mid-2024 ("2024-25"), as the LGBF does."""
    year = period[:4]
    return f"{year}-{(int(year) + 1) % 100:02d}" if year.isdigit() else ""


def source_per_head(figures: dict, unit: str) -> tuple[dict, str]:
    """A source table's figures per person: pounds per person, or counts per 1,000 people.
    Periods with no population yet are left out, never guessed."""
    people = population()
    money = {"pounds": 1, "thousand": 1000, "millions": 1e6}
    scale, shown_unit = (
        (money[unit], "£ per person") if unit in money else (1000, "per 1,000 people")
    )
    found = {}
    for (area, period), value in figures.items():
        if head := people.get((area, lgbf_year_of(period))):
            found[area, period] = value * scale / head
    return found, shown_unit


def per_head(figures: dict, unit: str) -> tuple[dict, str]:
    """Figures divided by the council's population that year: pounds a person, or for counts,
    per 1,000 people. Years without a population are left out, never guessed."""
    people = population()
    money = {"£000": 1000, "thousand": 1000, "£": 1, "pounds": 1}
    scale, shown = (money[unit], "£ per person") if unit in money else (1000, "per 1,000 people")
    found = {key: value * scale / people[key] for key, value in figures.items() if people.get(key)}
    return found, shown


def spending(request, council, choice, years, basis, per="total") -> dict:
    """One spending line of one service, from the councils' spending returns (LFR)."""
    rows = CouncilSpending.objects.order_by()
    service_areas = sorted(set(rows.values_list("service_area", flat=True).distinct()))
    if not service_areas:
        return {"empty": "No council spending is loaded yet."}
    area = request.GET.get("area")
    area = area if area in service_areas else service_areas[0]
    in_area = rows.filter(service_area=area)
    services = list(in_area.values_list("service_code", "service", "service_is_total").distinct())
    services.sort(key=lambda s: (not s[2], s[1]))
    service = request.GET.get("service")
    codes = [code for code, _, _ in services]
    service = service if service in codes else codes[0]
    in_service = in_area.filter(service_code=service)
    measures = list(
        in_service.values_list("measure_code", "measure", "measure_is_total", "unit").distinct()
    )
    measures.sort(key=lambda m: (not m[2], m[1]))
    measure = request.GET.get("measure")
    measure = measure if measure in [m[0] for m in measures] else measures[0][0]
    unit = next(m[3] for m in measures if m[0] == measure)
    field = "real_comparable_amount" if basis == "real" else "comparable_amount"
    figures = {
        (la, year): value
        for la, year, value in in_service.filter(measure_code=measure).values_list(
            "local_authority", "year", field
        )
        if value is not None
    }
    pattern, shown, note = FORMATS.get(unit, "#,##0"), UNITS.get(unit, unit), ""
    if per == "head":
        figures, shown = per_head(figures, unit)
        if not figures:
            note = "Population isn't loaded yet, so figures per person can't be shown."
        elif max(abs(v) for v in figures.values()) < 10:
            pattern = "#,##0.00"
    keys = latest({year for _, year in figures}, years)

    def show(value):
        return format_number(value, pattern)

    title = f"{dict((c, n) for c, n, _ in services)[service]}: " + next(
        m[1] for m in measures if m[0] == measure
    )
    if per == "head" and figures:
        title += ", per 1,000 people" if shown.startswith("per") else ", per person"
    series = compare.series(council, keys, figures, choice)
    here = request.GET.copy()
    for name in ("drill", "period"):
        here.pop(name, None)
    here["drill"], here["topic"] = "spending", "spending"
    found = section(
        title, keys, [(k, "") for k in keys], series, show, pattern, unit=shown, unit_note=shown,
        links=[f"?{here.urlencode()}&{urlencode({'period': key})}" for key in keys],
        drill_values=figures, drill_labels={}, drill_show=show, drill_pattern=pattern,
        drill_subtitle=f"Local Financial Returns, {area}, {shown}",
    )  # fmt: skip
    breaks = sorted(set(in_service.exclude(break_year="").values_list("break_year", flat=True)))
    return {
        "spend": {
            "areas": service_areas,
            "area": area,
            "services": services,
            "service": service,
            "measures": measures,
            "measure": measure,
            "breaks": breaks,
            "note": note,
        },
        "sections": [found] if keys else [],
    }


def topic_tables(topic: str) -> list:
    """The source tables in a topic that have councils' figures. Lists, such as a log of
    corrections, aren't figures over time, and Scotland's own tables have no council to show."""
    found = []
    for table in SourceTable.objects.order_by("source", "title"):
        if topic_of(table.key) != topic or "line" in table.dims:
            continue
        if SourceValue.objects.filter(table=table, area_type="council").exists():
            found.append(table)
    return found


def decimals(values) -> str:
    """Enough decimals for the figures' size: 1,061 but 6.59, so twenty years fit a page."""
    top = max((abs(v) for v in values), default=0)
    return "#,##0" if top >= 100 else "#,##0.0" if top >= 10 else "#,##0.##"


CARDS_VERSION = 2  # raise when table_figures reads differently


def table_figures(table, built, measure, chosen, months, years) -> tuple[dict, dict]:
    """Every council's figures for one measure and breakdown of a table. The same for every
    council's page, so kept until the table is built again (`warm_cards` fills them in ahead)."""
    since = None
    if months == "all":
        since = years["start"] or (years["end"] or timezone.now().year) - 3
    named = f"{CARDS_VERSION}:{table.pk}:{built}:{measure}:{months}:{since}:" + "|".join(
        f"{k}={v}" for k, v in sorted(chosen.items())
    )
    key = "figures:" + hashlib.sha256(named.encode()).hexdigest()  # any value, any length
    found = cache.get(key)
    if found is None:
        found = read_figures(table, measure, chosen, months, since)
        cache.set(key, found, 60 * 60 * 24 * 7)
    return found  # figures, and each figure's flag (flags.py)


def read_figures(table, measure, chosen, months, since) -> tuple[dict, dict]:
    rows = SourceValue.objects.filter(table=table, measure=measure).order_by()
    wanted = {k: v for k, v in chosen.items() if v != ALL}
    added = {k for k, v in chosen.items() if v == ALL}
    figures = {}
    picked = rows.filter(area_type="council", **{f"dims__{k}": v for k, v in wanted.items()})
    # Narrowed in the database: every month since 1986 is 15,000 rows for ten points.
    if months == "march":
        picked = picked.filter(period__endswith="-03")
    elif months == "all":
        picked = picked.filter(period__gte=str(since))
    hidden = set()  # added up with a part suppressed: not a total, so no figure
    flags = {}
    rows = picked.values_list("area", "period", "value", "dims", "flag")
    for area, period, value, row_dims, flag in rows:
        if set(row_dims) != set(chosen) or any(row_dims.get(k) != v for k, v in wanted.items()):
            continue
        if flag and not added:
            flags[area, period] = flag
        if value is None:
            if added:
                hidden.add((area, period))
            continue
        if added:
            figures[area, period] = figures.get((area, period), 0) + value
        else:
            figures[area, period] = value
    for key in hidden:
        figures.pop(key, None)
    return figures, flags


def warm_cards() -> int:
    """Each table's first view read ahead, after a build, so council pages open quickly
    (user's pick: faster first load). Tables already read are skipped. Returns how many."""
    from django.test import RequestFactory

    known = known_councils()
    if not known:
        return 0
    stamp = SourceTable.objects.order_by("-built_at").values_list("built_at", flat=True).first()
    marker = (
        f"warm:{CARDS_VERSION}:{stamp.timestamp() if stamp else 0}:{SourceTable.objects.count()}"
    )
    if cache.get(marker):
        return 0
    request = RequestFactory().get("/")
    choice = compare.Choice.read(["scotland", "family"], {}, set(known), known[0])
    years = {"start": None, "end": None, "options": []}
    count = 0
    for table in SourceTable.objects.order_by("key"):
        table_section(request, table, known[0], choice, years)
        count += 1
    cache.set(marker, True, 60 * 60 * 24 * 7)
    return count


def table_section(request, table, council, choice, years, per="total") -> dict | None:
    """One measure of one source table, its breakdowns chosen on its own card. Its choices are
    named `<table>.measure` and `<table>.<breakdown>`, so each card keeps its own."""
    prefix = f"{table.key}."
    measures = [
        (k, m["title"], m["unit"])
        for k, m in table.measures.items()
        if m["unit"] not in ("text", "date")
    ]
    if not measures:
        return None
    measure = request.GET.get(prefix + "measure")
    measure = measure if measure in [m[0] for m in measures] else measures[0][0]
    unit = next(m[2] for m in measures if m[0] == measure)
    rows = SourceValue.objects.filter(table=table, measure=measure).order_by()
    # The database finds the breakdowns and picks the chosen one's rows: a claimant table has
    # a quarter of a million.
    # They change only when the table is built again, so they're kept until then.
    built = table.built_at.timestamp() if table.built_at else 0
    combos = cache.get_or_set(
        f"combos:{table.pk}:{built}:{measure}",
        lambda: list(rows.filter(area_type="council").values_list("dims", flat=True).distinct()),
        60 * 60 * 24 * 7,
    )
    # Monthly, such as claimants, or a yearly release dated by its month, such as Ofcom's.
    monthly = table.period_kind == "month" and cache.get_or_set(
        f"monthly:{table.pk}:{built}",
        lambda: (
            len(periods_of := set(rows.values_list("period", flat=True).distinct()))
            > len({p[:4] for p in periods_of})
        ),
        60 * 60 * 24 * 7,
    )
    dims, chosen = [], {}
    for dim, about in table.dims.items():
        found = {c[dim] for c in combos if dim in c}
        # In the rules' order where they list the values (16 to 19, then 16, 17...).
        order = {v: i for i, v in enumerate(about.get("values", []))}
        values = sorted(found, key=lambda v: (order.get(v, len(order)), v))
        if not values:
            continue
        totals = [v for v in about.get("totals", []) if v in values]
        options = [(v, v) for v in values]
        # With no total, counts can be added up, such as every landlord's homes in a council
        # area. Averages and rates can't, so they show one value at a time; nor can values
        # that overlap or hold a total, which the rules mark by naming the `first` to show.
        if not totals and not about.get("first") and unit == "count" and len(values) > 1:
            options.insert(0, (ALL, f"All, added up ({len(values)})"))
            totals = [ALL]
        pick = request.GET.get(prefix + dim)
        first = about.get("first") if about.get("first") in values else values[0]
        pick = pick if pick in {k for k, _ in options} else (totals[0] if totals else first)
        chosen[dim] = pick
        dims.append({"name": prefix + dim, "title": about["title"], "options": options,
                     "value": pick})  # fmt: skip
    months = ""
    if monthly:
        months = request.GET.get(prefix + "months")
        months = months if months in ("march", "all") else "march"
    figures, flagged = table_figures(table, built, measure, chosen, months, years)
    per_note = ""
    if per == "head" and unit in PER_HEAD_UNITS and table.key != "nrs.population":
        figures, unit = source_per_head(figures, unit)  # user's pick: per person, any count
        per_note = ", per person" if unit.startswith("£") else ", per 1,000 people"
    periods, keys = {period for _, period in figures}, None
    if monthly:
        # March each year, the month the LGBF takes, or every month: the latest two years
        # unless a start is chosen.
        dims.append({"name": prefix + "months", "title": "Months", "value": months,
                     "options": [("march", "March each year, as the LGBF"),
                                 ("all", "Every month")]})  # fmt: skip
        if months == "march":
            periods = {p for p in periods if p.endswith("-03")}
        elif not years["start"]:
            keys = sorted(compare.within(sorted(periods), None, years["end"]))[-MONTHS:]
    if keys is None:
        keys = latest(periods, years)
    if not keys:
        return None
    pattern = FORMATS.get(unit) or decimals(figures.values())
    if (
        unit in MILLIONS
        and max((abs(v) for v in figures.values()), default=0) * MILLIONS[unit] >= 1e7
    ):
        # Whole pounds in the hundreds of millions (business rates) don't fit their columns:
        # shown in £ millions, the chart, the table and the drill-through alike.
        figures = {key: value * MILLIONS[unit] / 1e6 for key, value in figures.items()}
        unit, pattern = "millions", "#,##0.0"

    def show(value):
        return format_number(value, pattern)

    # Medians where possible (user's request): the publisher's own Scottish figure is often an
    # average or a total, so it's left for the table itself.
    series = compare.series(council, keys, figures, choice)
    labels = [shown(k, table.period_kind) for k in keys]  # "March 2025", not "2025-03"
    if months == "all":
        labels = [f"{label[:3]} {label[-4:]}" for label in labels]  # 24 columns: "Mar 2025"
    title, named = table.title, next(m[1] for m in measures if m[0] == measure)
    if len(measures) > 1:
        title += ": " + named
    title += per_note
    subtitle = named if len(measures) == 1 and named.lower() not in title.lower() else ""
    here = request.GET.copy()
    here.pop("drill", None)
    here.pop("period", None)
    here["drill"] = table.key
    return section(
        title,
        labels,
        [(label, "") for label in labels],
        series,
        show,
        pattern,
        links=[f"?{here.urlencode()}&{urlencode({'period': key})}" for key in keys],
        drill_values=figures,
        drill_labels={key: shown(key, table.period_kind) for _, key in figures},
        drill_show=show,
        drill_pattern=pattern,
        unit=UNITS.get(unit, unit),
        about=table.about,
        subtitle=subtitle,
        source=table.source,
        source_short=short(table.source),
        source_name=table_source(table),
        anchor=slugify(table.key),
        summary=card_summary(series, labels, show, pattern, points=unit in ("percent", "fraction")),
        unit_note=UNITS.get(unit, unit),
        flags={
            (area, n): flag_words(flag, table.source)
            for n, key in enumerate(keys)
            for (area, period), flag in flagged.items()
            if period == key
        },
        form={
            "measures": measures if len(measures) > 1 else [],
            "measure_name": prefix + "measure",
            "measure": measure,
            "dims": dims,
            # Every other choice on the page stays as it is.
            "keep": [
                (k, v)
                for k, values in request.GET.lists()
                for v in values
                if not k.startswith(prefix)
            ],  # fmt: skip
        },
    )


def spending_drill(request, council, choice, basis, per):
    """A spending line from the Spending topic, over the years beside the other councils."""
    from . import detail, drill

    found = spending(request, council, choice, {"start": None, "end": None}, basis, per)
    if not found.get("sections"):
        raise Http404("Nothing to show")
    item = found["sections"][0]
    context = drill.panel(
        request,
        title=item["title"],
        subtitle=item["drill_subtitle"] + (", real terms" if basis == "real" else ", cash"),
        values=item["drill_values"],
        labels={},
        council=council,
        groups=detail.groups(request.user, None, council),
        show=item["drill_show"],
        pattern=item["drill_pattern"],
        focus=request.GET.get("period", ""),
    )
    return drill.respond(request, context, reverse("council", args=[council]))


def table_drill(request, council, key, choice, years):
    """A source table's figure, as its card on the council page shows it, over time beside the
    other councils (`drill.py`)."""
    from . import detail, drill

    table = get_object_or_404(SourceTable, key=key)
    item = table_section(request, table, council, choice, {"start": None, "end": None})
    if item is None:
        raise Http404("Nothing to show")
    context = drill.panel(
        request,
        title=item["title"],
        subtitle=", ".join(filter(None, [item.get("subtitle"), table_source(table)]))
        + "".join(
            f", {dim['title']}: {dict(dim['options']).get(dim['value'], dim['value'])}"
            for dim in item["form"]["dims"]
        ),
        values=item["drill_values"],
        labels=item["drill_labels"],
        council=council,
        groups=detail.groups(request.user, None, council),
        show=item["drill_show"],
        pattern=item["drill_pattern"],
        focus=request.GET.get("period", ""),
    )
    return drill.respond(request, context, reverse("council", args=[council]))


def table_source(table) -> str:
    from bronze.public import SOURCES

    return SOURCES.get(table.source, table.source)


# My groups.


@never_cache
def groups(request):
    known = known_councils()
    if request.method == "POST":
        return save_group(request, None, known)
    return groups_page(request, known, safe_back(request.GET.get("back", "")))


def groups_page(request, known, back="", error="", group=None, status=200):
    template = "silver/group.html" if group and group.pk else "silver/groups.html"
    context = {
        "groups": CouncilGroup.objects.filter(owner=request.user),
        "councils": known,
        "back": back,
        "error": error,
        "group": group,
    }
    return render(request, template, context, status=status)


@never_cache
def group(request, pk):
    item = get_object_or_404(CouncilGroup, pk=pk, owner=request.user)
    known = known_councils()
    if request.method == "POST":
        return save_group(request, item, known)
    return groups_page(request, known, group=item)


def save_group(request, item, known):
    name = " ".join(request.POST.get("name", "").split())[:60]
    members = [c for c in known if c in request.POST.getlist("councils")]
    back = safe_back(request.POST.get("back", ""))
    taken = CouncilGroup.objects.filter(owner=request.user, name=name)
    if item:
        taken = taken.exclude(pk=item.pk)
    error = ""
    if not name or len(members) < 2:
        error = "A group needs a name and at least two councils."
    elif taken.exists():
        error = f"You already have a group called {name}."
    if error:
        draft = CouncilGroup(pk=item.pk if item else None, name=name, councils=members)
        return groups_page(request, known, back, error, draft, status=400)
    if item is None:
        item = CouncilGroup(owner=request.user)
    item.name, item.councils = name, members
    item.save()
    if back:
        joiner = "&" if "?" in back else "?"
        return redirect(f"{back}{joiner}add=g{item.pk}")
    return redirect("groups")


@require_POST
def delete_group(request, pk):
    item = get_object_or_404(CouncilGroup, pk=pk, owner=request.user)
    item.delete()
    return redirect("groups")


def safe_back(back: str) -> str:
    """Only back to a council page of this app, never elsewhere."""
    return back if back.startswith("/councils/") and "//" not in back else ""


# The data map.


@never_cache
def data_map(request):
    """Every source, its tables and how they join, as a diagram and as a list."""
    from core.diagram import Field, Source, Table, draw

    from .models import IndicatorValue
    from .rebuilds import CHECKS

    first = reverse("councils")
    figures = IndicatorValue.objects.filter(owner=None).count()
    lgbf = Source(
        "LGBF (Improvement Service)",
        [
            Table(
                "Indicators",
                [
                    Field("code", key=True),
                    Field("title"),
                    Field("service area"),
                    Field("family grouping"),
                ],
                href=reverse("indicators"),
                note=f"{layer.indicators(request.user).count()} indicators",
            ),
            Table(
                "Indicator figures",
                [
                    Field("council", "councils"),
                    Field("year", "periods"),
                    Field("period it covers"),
                    Field("indicator code"),
                    Field("value, numerator, denominator"),
                    Field("ranks, changes"),
                ],
                href=first,
                note=f"{figures:,} figures, real terms and cash",
            ),
            Table(
                "Averages",
                [
                    Field("group: Scotland or family"),
                    Field("year", "periods"),
                    Field("indicator code"),
                    Field("mean, median, LGBF's own"),
                ],
            ),
        ],
    )
    spending = CouncilSpending.objects.count()
    lfr = Source(
        "Council spending returns (LFR)",
        [
            Table(
                "Council spending",
                [
                    Field("council", "councils"),
                    Field("year", "periods"),
                    Field("return and service"),
                    Field("spending line"),
                    Field("cash, comparable, real terms"),
                ],
                href=f"{first}?topic=spending",
                note=f"{spending:,} figures; builds 21 LGBF costs as a check",
            ),
        ],
    )
    others: dict[str, Source] = {}
    for table in SourceTable.objects.order_by("source", "title"):
        source = others.setdefault(table.source, Source(table_source(table)))
        fields = [Field("area", "councils"), Field("period", "periods")]
        fields += [Field(item["title"].lower()) for item in table.dims.values()]
        fields.append(Field(f"{len(table.measures)} measures"))
        checks = [r.indicator for r in CHECKS.get(table.source, ()) if r.table == table.key]
        note = f"{table.row_count:,} values" + (f"; checks {', '.join(checks)}" if checks else "")
        source.tables.append(
            Table(
                table.title,
                fields,
                note=note,
                href=f"{first}?topic={slugify(topic_of(table.key))}#{slugify(table.key)}",
            )
        )
    shared = [
        Table(
            "Councils",
            [
                Field("council", key=True),
                Field("official codes"),
                Field("other spellings"),
                Field("health board, partnership"),
            ],
            note="32, by the LGBF's names",
        ),
        Table(
            "Periods",
            [
                Field("period", key=True),
                Field("kind: financial, calendar, month…"),
                Field("LGBF year, by a proved rule"),
            ],
        ),
    ]
    right = list(others.values())
    listing, used = [], set()
    for source in [lgbf, lfr, *right]:
        for table in source.tables:
            anchor = base = "t-" + slugify(f"{source.title} {table.title}")[:80]
            while anchor in used:
                anchor = f"{base}-{len(used)}"
            used.add(anchor)
            table.anchor = anchor
            joins = sorted({f.joins.title() for f in table.fields if f.joins})
            listing.append({"source": source.title, "table": table, "joins": joins})
    svg, _ = draw([lgbf, lfr], right, shared)
    return render(request, "silver/data_map.html", {"svg": svg, "listing": listing})
