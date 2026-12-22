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

from . import lfr, lfr_form, lfr_names, packs, pdf_text
from .guidance import Guidance
from .models import NameChoice, NameReview, NotFromGuidance

logger = logging.getLogger(__name__)

YEARS_BACK = 3  # to compare figures with
FAMILIES = ("lgbf", "lfr", *packs.TABLES)
FITS = 90  # how near the figures must be, of 100, to settle a name from the guidance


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
    found = lfr_names.questions(reading, earlier_readings(source, code, pack), pack, code)
    explain(found, lfr.Rules(pack, code), year)
    NameReview.objects.update_or_create(source=source, defaults={"questions": found})


def look_at_form(snapshot: Snapshot, pack: dict) -> None:
    """Ask early about names in a new year's blank form, for returns with no workbook yet."""
    year = snapshot.source.split("_")[1]
    content = gzip.decompress(snapshot.original.content)
    for code in pack["returns"]:
        source = f"lfr_{year}_{code}"
        if Snapshot.objects.filter(source=source, encoding="xlsx").exists():
            continue  # its workbook says more
        reading = lfr_form.read(content, code, year, pack)
        if reading is None or not reading.unknown:
            NameReview.objects.filter(source=source).delete()
            continue
        look(Snapshot(source=source), pack, reading)


def earlier_readings(source: str, code: str, pack: dict) -> list[lfr.Reading]:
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
    return earlier


def guidance(year: str, before: bool = False) -> tuple[str, Guidance] | None:
    """The guidance for a year, or the newest from before it: (its year, what it says)."""
    documents = Snapshot.objects.filter(
        source__startswith="lfr_", source__endswith="_guidance", encoding="pdf"
    )
    source = f"lfr_{year}_guidance"
    documents = (
        documents.filter(source__lt=source).order_by("-source", "-ingested_at")
        if before
        else documents.filter(source=source)
    )
    found = documents.select_related("original").first()
    if found is None:
        return None
    pages = pdf_text.text_of(found.sha256, lambda: gzip.decompress(found.original.content))
    return (found.source.split("_")[1], Guidance(pages)) if pages else None


def explain(questions: list[dict], rules: lfr.Rules, year: str) -> None:
    """Add what the guidance says: about each name, and about its likeliest matches before."""
    now, before = guidance(year), guidance(year, before=True)
    for item in questions:
        place = item["place"]
        across = (rules.spec["across"] == "services") == (item["kind"] == "services")
        where = {"column": place["column"]} if across else {"row": place["row"]}
        if now:
            item["guidance"] = describe(now, rules.code, [item["name"]], **where)
            said = [now[1].replaced(item["name"]), now[0]]
            item["said"] = [found | {"year": said[1]} for found in said[0]]
            for found in item["said"]:
                found["ids"] = [
                    key
                    for key, spec in getattr(rules, item["kind"]).items()
                    if any(
                        now[1].same_name(name.split(" > ")[-1], found["old"])
                        for name in spec["names"]
                    )
                ]
        for option in item["options"]:
            if before:
                names = getattr(rules, item["kind"])[option["id"]]["names"]
                option["guidance"] = describe(before, rules.code, names)


def describe(found: tuple[str, Guidance], code: str, names: list[str], **where) -> dict | None:
    year, document = found
    for name in reversed(names):  # the newest name first
        if text := document.describe(code, name, **where):
            return text | {"year": year}
    return None


def settle_from_guidance(pack: dict) -> int:
    """Settle a name only if the guidance says outright what it replaced, and the figures agree.

    Similar words and figures aren't enough: replaying past years, they were often wrong.
    Only the collector does this, and its tests and a person still come before anyone gets it.
    """
    wanted: dict[tuple, list] = {}
    for item in spending_questions(pack):
        for said in item.get("said", []):
            if len(said["ids"]) == 1:
                claims = wanted.setdefault((item["code"], item["kind"], said["ids"][0]), [])
                if all(name != item["name"] for name, *_ in claims):
                    claims.append((item["name"], item, said))
    count = 0
    for (code, kind, target), claims in wanted.items():
        if len(claims) != 1:  # it can't be both
            continue
        name, item, said = claims[0]
        match = next((option for option in item["options"] if option["id"] == target), None)
        key = {"code": code, "kind": kind, "name": name}
        if not match or (match["figures"] or 0) < FITS:
            continue
        if NotFromGuidance.objects.filter(**key).exists():
            continue
        NameChoice.objects.get_or_create(
            family="lfr",
            **key,
            defaults={
                "action": lfr_names.SAME,
                "target": target,
                "decided_by": "The guidance",
                "evidence": f"{said['year']} guidance, page {said['page']}: {said['text']}"[:1000],
            },
        )
        count += 1
    return count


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
            item = item | {"year": year}  # whose evidence this is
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
                "evidence": "",
            },
        )
    return len(kept)


def forget(keys: list[dict]) -> int:
    count = 0
    for key in keys:
        wanted = {part: str(key.get(part, "")) for part in ("family", "code", "kind", "name")}
        found = NameChoice.objects.filter(**wanted)
        if found.exclude(evidence="").exists():
            del wanted["family"]
            NotFromGuidance.objects.get_or_create(**wanted)
        count += found.delete()[0]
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
        why = {(item.kind, item.name.split(" > ")[-1]): item for item in new}
        for item in done:
            key = {part: item[part] for part in ("code", "kind", "name")}
            values = {part: item.get(part) or "" for part in ("action", "target", "title")}
            said = why.get((item["kind"], item["name"].split(" > ")[-1]))
            values |= {"totals": item.get("totals", []), "settled": True}
            values |= {"decided_by": said.decided_by if said else by}
            values |= {"evidence": said.evidence if said else ""}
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
