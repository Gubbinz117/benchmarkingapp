"""Watch the other sources' files (bronze/public.py, read by tidy.py) for layout changes, and draft
the next pack. Used by `manage.py watch_sources` in the collector, as `watch.py` is for the LGBF.

Each table is read with the newest pack. A renamed column or a new spelling of a council goes in
the draft only when the figures prove it: the version before, read with the pack it was made for,
holds the same values for the same councils, periods and breakdowns. A new column nobody uses is
left out. Anything else (a new breakdown value, a sheet that moved, a table that can't be found)
waits for a person, with the reason.

What the files say is untrusted: names are cleaned (`watch.plain`) before they go anywhere.
"""

import copy
import logging
from collections import Counter

from bronze.models import Snapshot

from . import datasets, packs, tidy
from .watch import CHOSEN, MIN_DIFFERENT, MIN_ROWS, PROVED, Draft, plain, quoted

logger = logging.getLogger(__name__)


def draft_for(base: dict, choices: dict | None = None) -> Draft:
    """An empty draft: the newest pack, numbered as the next."""
    content = copy.deepcopy(base)
    content["number"] = base["number"] + 1
    return Draft(content, choices=choices or {})


def usable(name: str) -> str:
    """The name as a pack can hold it, or "" if cleaning it would change what it matches."""
    safe = plain(name, 200)
    return safe if safe and tidy.plain(safe) == tidy.plain(name) else ""


def figures(spec: dict, snapshots: list[Snapshot], councils: dict, engine: int = 0) -> dict | None:
    """Every figure a table's files give, by council, period, measure and breakdown."""
    try:
        reading = datasets.read(spec, snapshots, councils, engine)
    except tidy.ReadError as error:
        logger.info("%s can't be read by these rules: %s", ", ".join(map(str, snapshots)), error)
        return None
    return {v.key: (v.value, v.text, v.area_type) for v in reading.values}


def older_of(snapshots: list[Snapshot]) -> list[Snapshot]:
    """The version before each file's newest, where there is one."""
    return [old for snapshot in snapshots if (old := snapshot.older().last()) is not None]


def proves(before: dict, after: dict, wanted, least: int = MIN_ROWS, share: float = PROVED) -> bool:
    """Most figures both have for the `wanted` keys are the same, and they aren't all one value."""
    shared = [key for key in after if wanted(key) and key in before]
    if len(shared) < least:
        return False
    same = sum(before[key][:2] == after[key][:2] for key in shared)
    different = Counter(after[key][:2] for key in shared)
    return len(different) >= MIN_DIFFERENT and same >= share * len(shared)


def ask(draft: Draft, key: str, kind: str, name: str, label: str, options, others=(), chosen=""):
    """Something for a person to answer on the To settle page (same form as the LGBF's)."""

    def listed(names):
        return [{"id": option, "title": option} for option in names if option]

    draft.questions[key, kind, name] = {
        "family": draft.content["source"], "code": key,
        "area": draft.content["tables"][key]["title"], "kind": kind, "name": name,
        "label": label, "answers": [], "chosen": chosen, "options": listed(options),
        "others": listed(others),
    }  # fmt: skip


def compare_all(draft: Draft) -> None:
    """Every table of the source, each against the version before its newest files."""
    base = copy.deepcopy(draft.content)
    for key in draft.content["tables"]:
        try:
            compare(draft, key, base)
        except Exception:  # one table must not stop the others
            logger.exception("Couldn't compare %s", key)
            draft.add(key, f"{draft.content['tables'][key]['title']} couldn't be compared", "",
                      proved=False)  # fmt: skip


def compare(draft: Draft, key: str, base: dict) -> None:
    spec, title = draft.content["tables"][key], draft.content["tables"][key]["title"]
    snapshots = datasets.newest(spec)
    if snapshots is None:
        return  # not saved yet: the fetch says so
    councils = draft.content["councils"]
    try:
        reading = datasets.read(spec, snapshots, councils)
    except tidy.ReadError as error:
        draft.add(key, f"{title} can't be read: {plain(str(error), 200)}", "", proved=False)
        return
    old = older_of(snapshots)
    before = (
        figures(base["tables"][key], old, base["councils"], datasets.engine_of(base))
        if old
        else None
    )

    said = set(reading.problems)
    missing = [m for m, item in spec["measures"].items()
               if item["names"] and f"Missing column: {item['names'][0]}" in said]  # fmt: skip
    unknown = list(dict.fromkeys(name for name in reading.unknown_columns if usable(name)))
    renamed = rename_columns(draft, key, missing, unknown, before, snapshots)
    unknown = [name for name in unknown if name not in renamed.values()]
    missing = [m for m in missing if m not in renamed]
    for measure in missing:
        was = spec["measures"][measure]["names"][0]
        ask(draft, key, "column", measure, f"Which column is {was}?",
            [usable(name) for name in unknown])  # fmt: skip
        shown = ", ".join(quoted(name) for name in unknown[:20]) or "none"
        draft.add(key, f"{title}: no column found for {quoted(was)}", f"Unknown columns: {shown}.",
                  proved=False)  # fmt: skip
    if not missing:
        for name in unknown:
            spec.setdefault("ignore", []).append(usable(name))
            why = "This pack leaves it out. Ask Claude if you'd like it in the app."
            draft.add(key, f"{title}: a new column, {quoted(name)}, isn't used", why)
    for dim, values in reading.unknown_values.items():
        shown = ", ".join(quoted(value) for value in values[:10])
        draft.add(key, f"{title}: new values of {dim}: {shown}", "", proved=False)
    for problem in reading.problems:
        if not problem.startswith("Missing column: "):
            draft.add(key, f"{title}: {plain(problem, 200)}", "", proved=False)
    if before is not None and not missing:
        new_spellings(draft, key, before, figures(spec, snapshots, councils) or {})


def rename_columns(draft, key, missing, unknown, before, snapshots) -> dict[str, str]:
    """Each missing measure that exactly one unknown column proves to be, or a person chose."""
    spec, found = draft.content["tables"][key], {}
    councils = draft.content["councils"]

    def trial(measure: str, name: str) -> dict:
        tried = copy.deepcopy(spec)
        tried["measures"][measure]["names"] = [*tried["measures"][measure]["names"], usable(name)]
        return figures(tried, snapshots, councils) or {}

    proved = {}
    for measure in missing:
        if before is None:
            continue
        named = spec["measures"][measure].get("measure", measure)

        def wanted(k, named=named):
            return k[2] == named  # Value.key: area, period, measure, breakdowns

        proved[measure] = [name for name in unknown if proves(before, trial(measure, name), wanted)]
    for measure in missing:
        was = spec["measures"][measure]["names"][0]
        names = proved.get(measure, [])
        rivals = [m for m, others in proved.items() if m != measure and set(others) & set(names)]
        chosen = draft.choices.get((key, "column", measure))
        if len(names) == 1 and not rivals:
            name, why = names[0], "Its values are the same in the rows both versions have."
            what = f"{quoted(name)} is the new name of {quoted(was)}"
        elif chosen in {usable(name) for name in unknown}:
            name = next(n for n in unknown if usable(n) == chosen)
            why, what = CHOSEN, f"{quoted(name)} is {quoted(was)}"
        else:
            continue
        spec["measures"][measure]["names"].append(usable(name))
        draft.add(key, f"{spec['title']}: {what}", why)
        ask(draft, key, "column", measure, f"Which column is {was}?",
            [usable(n) for n in unknown], (), usable(name))  # fmt: skip
        found[measure] = name
    return found


def new_spellings(draft: Draft, key: str, before: dict, after: dict) -> None:
    """A council that's gone where a name nobody knows has come: the same one, if its figures are
    the same as the council's were. Otherwise a person decides."""
    councils, title = draft.content["councils"], draft.content["tables"][key]["title"]
    had = {k[0] for k, v in before.items() if v[2] == "council"}
    has = {k[0] for k, v in after.items() if v[2] == "council"}
    gone = sorted(had - has)
    strangers = sorted({k[0] for k, v in after.items() if v[2] != "council"}
                       - {k[0] for k in before})  # fmt: skip
    if not gone or not strangers:
        return
    for name in strangers:
        safe = usable(name)
        label = f"Which council is {quoted(name)}?"
        chosen = draft.choices.get((key, "council", safe))

        def same(council, name=name):
            old = {k[1:]: v for k, v in before.items() if k[0] == council}
            new = {k[1:]: v for k, v in after.items() if k[0] == name}
            # One council has few figures: every one the same, and at least a few.
            return proves(old, new, lambda k: True, least=4, share=1)

        matches = [council for council in gone if same(council)]
        if safe and chosen in councils:
            council, why = chosen, CHOSEN
        elif safe and len(matches) == 1:
            council, why = matches[0], "Its figures are the same in the periods both versions have."
        else:
            if safe:
                ask(draft, key, "council", safe, label, gone, sorted(councils))
            draft.add(key, f"{title}: a council name nobody knows: {quoted(name)}", "",
                      proved=False)  # fmt: skip
            continue
        councils.setdefault(council, []).append(safe)
        gone.remove(council)
        ask(draft, key, "council", safe, label, [council, *gone], sorted(councils), council)
        draft.add(key, f"{quoted(name)} is another spelling of {quoted(council)}", why)


def finish(draft: Draft, base: dict, made: str) -> Draft:
    """Date and explain the draft, then test it: it must read every table's newest files, and
    read the versions before them exactly as the published pack does."""
    from .watch import explain

    explain(draft, made)
    try:
        packs.validate(draft.content)
    except packs.PackError as error:
        draft.problems.append(f"The draft isn't a valid pack: {plain(str(error), 200)}")
        number, why = draft.content["number"], draft.content["why"]
        draft.content = copy.deepcopy(base) | {"number": number, "made": made, "why": why}
        return draft
    problem, _ = packs.try_pack(draft.content)
    if problem:
        draft.problems.append(plain(problem, 300))
    for key, spec in draft.content["tables"].items():
        snapshots = datasets.newest(spec)
        old = older_of(snapshots or [])
        if not old:
            continue
        was = figures(base["tables"][key], old, base["councils"], datasets.engine_of(base))
        now = figures(spec, old, draft.content["councils"])
        if was is not None and now != was:
            draft.problems.append(f"{spec['title']}: the version before would read differently")
    return draft
