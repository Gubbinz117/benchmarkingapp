"""Questions about names the rules don't know, and what people chose (docs/NAMES.md).

The app and the collector both keep these. In the app a choice applies to that install as soon
as the workbooks are read again. In the collector it goes into the next rule pack.
"""

import gzip
import io
import logging
import warnings

import openpyxl

from bronze.models import Snapshot

from . import lfr, lfr_names, packs
from .models import NameChoice, NameReview

logger = logging.getLogger(__name__)

YEARS_BACK = 3  # to compare figures with
FAMILIES = ("lgbf", "lfr")


class ChoiceError(Exception):
    pass


# Council spending: the rules with this install's choices


def as_dicts(choices) -> list[dict]:
    names = ("code", "kind", "name", "action", "target", "title", "totals")
    return [{name: getattr(choice, name) for name in names} for choice in choices]


def effective(pack: dict) -> dict:
    """The LFR rules with the settled choices added. Published rules win over a choice."""
    choices = NameChoice.objects.filter(family="lfr", settled=True)
    if not choices:
        return pack
    try:
        return lfr_names.apply(pack, as_dicts(choices))
    except lfr.PackShapeError:
        logger.exception("The choices of names don't fit the rules, so they're left out")
        return pack


def look(snapshot: Snapshot, pack: dict, reading: lfr.Reading) -> None:
    """Keep the questions one workbook raises, with evidence, or clear them."""
    source = snapshot.source
    if not reading.unknown:
        NameReview.objects.filter(source=source).delete()
        return
    _, year, code = source.split("_", 2)
    earlier, seen = [], set()
    past = Snapshot.objects.filter(
        source__startswith="lfr_", source__endswith=f"_{code}", encoding="xlsx", source__lt=source
    )
    for version in past.order_by("-source", "-ingested_at"):
        if version.source in seen or version.source.split("_", 2)[2] != code:
            continue
        seen.add(version.source)
        content = gzip.decompress(version.original.content)
        old_year = version.source.split("_")[1]
        earlier.append(lfr.read(content, code, old_year, pack, lfr.council_names(pack)))
        if len(earlier) == YEARS_BACK:
            break
    NameReview.objects.update_or_create(
        source=source,
        defaults={"questions": lfr_names.questions(reading, earlier, pack, code)},
    )


def spending_questions(pack: dict) -> list[dict]:
    """The questions of every workbook. One asked in several years is asked once, with the
    evidence of the year it's clearest in: usually the first, as the year before had the old name.
    """

    def best(item: dict) -> float:
        return item["options"][0]["score"] if item["options"] else -1

    found: dict[tuple, dict] = {}
    answered = {
        (choice.code, choice.kind, choice.name)
        for choice in NameChoice.objects.filter(family="lfr", error="")
    }
    for review in NameReview.objects.order_by("-source"):
        _, year, code = review.source.split("_", 2)
        if code not in pack["returns"]:
            continue
        rules = lfr.Rules(pack, code)
        for item in review.questions:
            key = code, item["kind"], item["name"]
            if key in answered:
                continue
            if key in found:
                found[key]["years"].append(year)
                if best(item) <= best(found[key]):
                    continue
                item = item | {"years": found[key]["years"]}
            offered = {option["id"] for option in item["options"]}
            others = [
                {"id": name, "title": spec["title"]}
                for name, spec in getattr(rules, item["kind"]).items()
                if name not in offered
            ]
            found[key] = item | {
                "family": "lfr",
                "code": code,
                "area": rules.spec["title"],
                "years": item.get("years", [year]),
                "others": sorted(others, key=lambda other: other["title"]),
                "answers": [lfr_names.NEW, lfr_names.IGNORE],
                "chosen": "",
            }
    return list(found.values())


def save(questions: list[dict], answers: list[dict], by: str = "") -> int:
    """Keep the answers to questions that are really asked. Anything else is refused."""
    asked = {(q["family"], q["code"], q["kind"], q["name"]): q for q in questions}
    kept = []
    for answer in answers:
        key = tuple(str(answer.get(part, "")) for part in ("family", "code", "kind", "name"))
        question, action = asked.get(key), answer.get("action")
        if question is None:
            raise ChoiceError("One of these was already settled. Look again.")
        target, title = str(answer.get("target", "")), str(answer.get("title", ""))
        if action == lfr_names.SAME:
            if target not in {item["id"] for item in question["options"] + question["others"]}:
                raise ChoiceError(f"That isn't an answer for {question['label']}.")
        elif action in question["answers"]:
            target = ""
        else:
            raise ChoiceError(f"That isn't an answer for {question['label']}.")
        if action == lfr_names.NEW:
            title = " ".join(title.split())[:200] or question["label"].split(" > ")[-1][:200]
        family, code, kind, name = key
        kept.append((family, code, kind, name, action, target, title))
    for family, code, kind, name, action, target, title in kept:
        NameChoice.objects.update_or_create(
            family=family,
            code=code,
            kind=kind,
            name=name,
            defaults={
                "action": action,
                "target": target,
                "title": title if action == lfr_names.NEW else "",
                "totals": [],
                "settled": family != "lfr",
                "error": "",
                "decided_by": by,
            },
        )
    return len(kept)


def forget(keys: list[dict]) -> int:
    count = 0
    for key in keys:
        wanted = {part: str(key.get(part, "")) for part in ("family", "code", "kind", "name")}
        count += NameChoice.objects.filter(**wanted).delete()[0]
    return count


def known(pack: dict, choice: NameChoice) -> bool:
    if choice.code not in pack["returns"] or choice.kind not in lfr_names.KINDS:
        return False
    return choice.name in lfr.Rules(pack, choice.code).by_name[choice.kind]


def settle_waiting(pack: dict) -> None:
    """Complete new choices from the files that raised them, so they can be used.

    `pack` is the published rules, without any choices.
    """
    for choice in NameChoice.objects.filter(family="lfr"):
        if known(pack, choice):  # published since
            choice.delete()
    waiting = NameChoice.objects.filter(family="lfr", settled=False, error="")
    for code in sorted(set(waiting.values_list("code", flat=True))):
        base, new = effective(pack), waiting.filter(code=code)
        sheets = {
            year: opened(content, base)
            for year, content in newest_of(code, NameReview.objects.values("source"))
        }

        def read(rules, code, sheets=sheets):
            return [read_sheets(found, code, year, rules) for year, found in sheets.items()]

        try:
            done = lfr_names.settle(base, as_dicts(new), read)
        except lfr.PackShapeError as error:
            logger.exception("Choices of names for LFR %s can't be used", code)
            new.update(error=str(error)[:500])
            continue
        by = new.first().decided_by
        for item in done:
            key = {part: item[part] for part in ("code", "kind", "name")}
            values = {part: item.get(part) or "" for part in ("action", "target", "title")}
            values |= {"totals": item.get("totals", []), "settled": True, "decided_by": by}
            NameChoice.objects.update_or_create(family="lfr", **key, defaults=values)


def newest_of(code: str, sources):
    seen = set()
    found = Snapshot.objects.filter(source__in=sources, source__endswith=f"_{code}")
    for snapshot in found:
        if snapshot.source not in seen and snapshot.source.split("_", 2)[2] == code:
            seen.add(snapshot.source)
            yield snapshot.source.split("_")[1], gzip.decompress(snapshot.original.content)


def opened(content: bytes, pack: dict) -> dict[str, list]:
    """The councils' sheets, opened once because reading them again is quick."""
    name = lfr.council_names(pack)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # openpyxl's, about headers and footers
        book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        titles = ((sheet, name(" ".join(sheet.title.split()))) for sheet in book.worksheets)
        return {
            council: [list(row) for row in sheet.values] for sheet, council in titles if council
        }


def read_sheets(sheets: dict, code: str, year: str, pack: dict) -> lfr.Reading:
    reading, rules = lfr.Reading(), lfr.Rules(pack, code)
    for council, rows in sheets.items():
        lfr.read_sheet(rows, council, rules, year, reading)
    reading.drop_doubtful_sums()
    return reading


def published() -> dict | None:
    pack = packs.active_pack("lfr")
    return pack.content if pack else None
