"""Names in the council spending workbooks that the rules don't know: what they might be, and
new rules made from what a person decided.

Suggestions weigh the wording against last year's figures. Replaying past years put the right
one first for nine renames in ten, but new lines can look just like old ones, so nothing is
ever used without a person's choice (docs/datasets/02-lfr.md).
"""

import copy
import re
from collections import Counter, defaultdict

from . import lfr

KINDS = {"services": "service", "lines": "line"}
SAME, NEW, IGNORE = "same", "new", "ignore"
ENOUGH = 8  # figures to compare before they count as evidence
SHOWN = 3
ROUNDS = 4  # of reading again after learning names
FITS = 0.95  # how much of a new item must be missing from a total for it to count in it
SMALL = {"the", "of", "and", "or", "to", "for", "in", "by", "from", "only", "total", "please",
         "include", "exclude", "including", "excluding"}  # fmt: skip


def words(text: str) -> Counter:
    found = [word for word in text.split() if word not in SMALL and word != ">"]
    return Counter(word[:-1] if word.endswith("s") and len(word) > 3 else word for word in found)


def alike(one: str, other: str) -> float:
    """From 0 to 1. The last heading says most, as the ones above it change more often."""

    def share(a: str, b: str) -> float:
        a, b = words(a), words(b)
        if not a or not b:
            return float(a == b)
        return 2 * (a & b).total() / (a.total() + b.total())

    return 0.8 * share(one.split(" > ")[-1], other.split(" > ")[-1]) + 0.2 * share(one, other)


def close(now: dict, before: dict) -> float | None:
    """How near two years' figures are, from 0 to 1, or None if there are too few to tell."""
    pairs = [(now[key], before[key]) for key in now if key in before and (now[key] or before[key])]
    if len(pairs) < ENOUGH:
        return None
    size = sum(abs(a) + abs(b) for a, b in pairs)
    return max(0.0, 1 - sum(abs(a - b) for a, b in pairs) / size)


def questions(reading: lfr.Reading, earlier: list[lfr.Reading], pack: dict, code: str) -> list:
    """Each unknown name, with the most likely answers. `earlier` is the years before, newest
    first. Only lines this year doesn't have under a known name are suggested."""
    rules, found = lfr.Rules(pack, code), []
    for (kind, name), count in reading.unknown.items():
        position = list(KINDS).index(kind)
        have = {key[1 + position] for key in reading.amounts}
        now = reading.strange.get((kind, name), {})
        options = []
        for key, item in getattr(rules, kind).items():
            if key in have:
                continue
            before = next((b for past in earlier if (b := figures_of(past, position, key))), None)
            if before is None:
                continue
            wording = max(alike(name, known) for known in item["names"])
            figures = close(now, before)
            score = wording * 0.6 if figures is None else (wording + figures) / 2
            options.append(
                {
                    "id": key,
                    "title": item["title"],
                    "score": round(score, 3),
                    "words": round(wording * 100),
                    "figures": None if figures is None else round(figures * 100),
                    "total": round(sum(before.values())),
                }
            )
        options.sort(key=lambda option: -option["score"])
        found.append(
            {
                "kind": kind,
                "name": name,
                "label": reading.labels.get((kind, name), name),
                "count": count,
                "total": round(sum(now.values())),
                "options": options[:SHOWN],
            }
        )
    return sorted(found, key=lambda item: (item["kind"] != "services", item["name"]))


def figures_of(reading: lfr.Reading, position: int, key: str) -> dict:
    return {
        (found[0], found[2 - position]): amount.value
        for found, amount in reading.amounts.items()
        if found[1 + position] == key
    }


def new_id(title: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", title.casefold()).strip("_")[:40].strip("_")
    base = base if base[:1].isalpha() else f"line_{base}".rstrip("_")
    name, number = base, 2
    while name in taken:
        name, number = f"{base}_{number}", number + 1
    return name


def apply(pack: dict, choices: list[dict]) -> dict:
    """The rules with these choices added. A name the rules already know is left as it is.

    A choice has `code`, `kind`, `name` and `action`. `target` is the id it belongs to, or the
    id for something new, which also has a `title` and the `totals` it counts in (see `settle`).
    Raises PackShapeError if the result isn't a valid pack.
    """
    made = copy.deepcopy(pack)
    for choice in choices:
        code, kind, name = choice["code"], choice["kind"], choice["name"]
        if code not in made["returns"] or kind not in KINDS:
            continue
        rules, spec = lfr.Rules(made, code), made["returns"][code]
        if name in rules.by_name[kind]:
            continue
        items, target = getattr(rules, kind), choice.get("target", "")
        if choice["action"] == IGNORE:
            spec["ignore"][kind].append(name)
        elif target in items:
            items[target]["names"].append(name)
        elif choice["action"] == NEW and target:
            spec[kind][target] = {"title": choice["title"], "names": [name]}
            for total in choice.get("totals", ()):
                if total in items and target not in items[total].get("total_of", ()):
                    # A line shared by the returns gets a copy here: the others lack this part.
                    item = spec[kind].setdefault(total, copy.deepcopy(items[total]))
                    item.setdefault("total_of", []).append(target)
        else:
            raise lfr.PackShapeError(f"There's no {KINDS[kind]} called {target}")
    if made != pack:
        lfr.validate(made)
    return made


def settle(pack: dict, choices: list[dict], read) -> list[dict]:
    """The choices, completed by reading the files again with them.

    New items get an id and the totals they count in. Learning a name can put the lines after
    it under another heading, so the same line under a new heading gets the same answer.
    `read(pack, code)` gives this return's readings with those rules.
    """
    choices = [dict(choice) for choice in choices]
    for choice in choices:
        if choice["action"] == NEW and not choice.get("target"):
            code, kind = choice["code"], choice["kind"]
            taken = set(getattr(lfr.Rules(pack, code), kind)) | set(pack["lines"])
            taken |= {c.get("target") for c in choices if (c["code"], c["kind"]) == (code, kind)}
            choice["title"] = " ".join(choice["title"].split())[:200] or choice["name"][:200]
            choice["target"] = new_id(choice["title"], taken)
    for code in sorted({choice["code"] for choice in choices} & set(pack["returns"])):
        for _ in range(ROUNDS):
            readings = read(apply(pack, choices), code)
            answered = {
                (choice["kind"], choice["name"].split(" > ")[-1]): choice
                for choice in choices
                if choice["code"] == code
            }
            unknown = dict.fromkeys(name for reading in readings for name in reading.unknown)
            again = [
                answer | {"name": name}
                for kind, name in unknown
                if (answer := answered.get((kind, name.split(" > ")[-1])))
                and answer["name"] != name
            ]
            if not again:
                break
            choices += again
        made = apply(pack, choices)
        for choice in choices:
            if choice["code"] == code and choice["action"] == NEW:
                choice["totals"] = []
        for part, total in short_totals(made, pack, code, readings):
            for choice in choices:
                if (choice["code"], choice.get("target")) == (code, part):
                    choice.setdefault("totals", []).append(total)
    apply(pack, choices)  # raises if it isn't valid
    return choices


def short_totals(pack: dict, before: dict, code: str, readings: list) -> list[tuple[str, str]]:
    """(new item, total) for each total that is short by exactly the new item's figures."""
    rules, old, found = lfr.Rules(pack, code), lfr.Rules(before, code), []
    for position, kind in enumerate(KINDS):
        items = getattr(rules, kind)
        fresh = [key for key in items if key not in getattr(old, kind)]
        for total, item in items.items():
            if not fresh or not item.get("total_of") or total in fresh:
                continue
            short: dict[tuple, float] = {}
            parts: dict[tuple, float] = defaultdict(float)
            values: dict[str, dict] = {part: {} for part in fresh}
            for number, reading in enumerate(readings):
                for (council, *pair), amount in reading.amounts.items():
                    place = number, council, pair[1 - position]
                    if pair[position] == total:
                        short[place] = amount.value
                    elif pair[position] in item["total_of"]:
                        parts[place] += amount.value
                    elif pair[position] in values:
                        values[pair[position]][place] = amount.value
            short = {place: value - parts[place] for place, value in short.items()}
            for part, figures in values.items():
                figures = {place: value for place, value in figures.items() if place in short}
                size = sum(map(abs, figures.values()))
                gained = sum(abs(short[p]) - abs(short[p] - value) for p, value in figures.items())
                if size and gained >= FITS * size:
                    found.append((part, total))
                    for place, value in figures.items():
                        short[place] -= value
    return found
