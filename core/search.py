"""Search everywhere (user's pick, 2026-12-23): one box that finds councils, topics, indicators,
every source's tables and measures, and the person's own groups, datasets and reports.

Only what the person can see: indicators through their own layer, and their own things only.
Words match anywhere, in any order; a match at the start of a name comes first.
"""

from django.shortcuts import render
from django.urls import reverse
from django.utils.text import slugify
from django.views.decorators.cache import never_cache

from gold.models import Dataset, Notebook
from reports.models import Report
from silver import areas, layer
from silver.models import SourceTable
from silver.topics import short, topic_of

FEW = 6  # of each kind, in the list under the box
MANY = 60  # on the results page
KINDS = [
    ("council", "Councils"),
    ("topic", "Topics"),
    ("indicator", "Indicators"),
    ("table", "Source tables"),
    ("measure", "Figures in source tables"),
    ("mine", "Yours"),
]


def words_of(text: str) -> list[str]:
    return [w for w in text.lower().split() if w]


def score(words: list[str], name: str, extra: str = "") -> int | None:
    """None if any word is missing; lower is better."""
    title, everything = name.lower(), f"{name} {extra}".lower()
    if not all(w in everything for w in words):
        return None
    if title.startswith(" ".join(words)):
        return 0
    if all(w in title for w in words):
        return 1
    return 2


def council_of(user) -> str:
    known = sorted(areas.councils())
    return user.council if user.council in known else (known[0] if known else "")


def find(user, text: str, most: int) -> list[tuple[str, str, list[dict]]]:
    """What matches, by kind: each a title, where it's shown, a link, and a word on what it is."""
    words = words_of(text)[:8]
    if not words:
        return []
    found = {kind: [] for kind, _ in KINDS}

    def add(kind, rank, title, href, note=""):
        if rank is not None:
            found[kind].append((rank, title.lower(), {"title": title, "href": href, "note": note}))

    own = council_of(user)
    for name in sorted(areas.councils()):
        add("council", score(words, name), name, reverse("council", args=[name]), "Council")
    here = reverse("council", args=[own]) if own else reverse("councils")
    indicators = list(
        layer.indicators(user).only("code", "title", "sort_code", "service_area", "owner")
    )
    tables = list(SourceTable.objects.only("key", "title", "source", "measures", "about"))
    topics = {i.service_area for i in indicators if i.service_area}
    topics |= {topic_of(t.key) for t in tables}
    for name in sorted(t for t in topics if t):
        add("topic", score(words, name), name, f"{here}?topic={slugify(name)}", f"Topic, {own}")
    for item in indicators:
        add(
            "indicator",
            score(words, item.title, f"{item.code} {item.sort_code} {item.service_area}"),
            item.title,
            reverse("indicator", args=[item.code]),
            f"LGBF {item.sort_code or item.code}, {item.service_area}",
        )
    for table in tables:
        topic = slugify(topic_of(table.key))
        href = f"{here}?topic={topic}#{slugify(table.key)}"
        add(
            "table",
            score(words, table.title, f"{short(table.source)} {table.key}"),
            table.title,
            href,
            f"{short(table.source)}, {topic_of(table.key)}",
        )
        for about in (table.measures or {}).values():
            if about.get("unit") == "text":
                continue
            title = about.get("title", "")
            add("measure", score(words, title), title, href, f"In {table.title}")
    for pk, name in Notebook.objects.filter(owner=user).values_list("pk", "name"):
        add("mine", score(words, name), name, reverse("notebook", args=[pk]), "Your flow")
    for pk, name, flow in Dataset.objects.filter(notebook__owner=user).values_list(
        "pk", "name", "notebook__name"
    ):
        href = reverse("dataset", args=[pk])
        add("mine", score(words, name, flow), name, href, f"Your dataset, {flow}")
    for pk, name in Report.objects.filter(owner=user).values_list("pk", "name"):
        add("mine", score(words, name), name, reverse("report", args=[pk]), "Your report")
    from core.models import CouncilGroup

    for pk, name in CouncilGroup.objects.filter(owner=user).values_list("pk", "name"):
        add("mine", score(words, name), name, reverse("group", args=[pk]), "Your group")
    result = []
    for kind, title in KINDS:
        items = sorted(found[kind], key=lambda x: (x[0], x[1]))
        seen, kept = set(), []
        for _, _, item in items:  # a measure named in several tables shows each table once
            key = (item["title"], item["href"])
            if key not in seen:
                seen.add(key)
                kept.append(item)
        if kept:
            result.append((kind, title, kept[:most], len(kept)))
    return result


@never_cache
def search(request):
    text = request.GET.get("q", "").strip()[:200]
    few = request.GET.get("panel") == "1"  # the list under the box (search.js)
    results = find(request.user, text, FEW if few else MANY)
    template = "core/search_list.html" if few else "core/search.html"
    return render(request, template, {"q": text, "results": results})
