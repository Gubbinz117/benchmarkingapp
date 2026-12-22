"""The To settle page: what the rules don't know yet, and what it might be (docs/NAMES.md)."""

from django.db.models import Max
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from accounts.access import admin_required
from bronze.lfr import RETURNS
from bronze.models import Snapshot

from . import ask_claude, collector_api, lfr_form, review, topics
from .collector_api import CollectorError
from .mappings import BY_SOURCE
from .models import Build, NameChoice, RulePack

TITLES = {"lfr": "Council spending", "lgbf": "LGBF", **topics.SHORT}
LIKELY = 0.5  # the least a match must score to be filled in
PARTS = ("family", "code", "kind", "name")
MESSAGES = {
    "loading": "Saved. The figures load within a couple of minutes.",
    "saved": "Saved.",
    "making": "Saved. The collector is testing the new rules, which takes a few minutes. "
    "You'll get a notice when the pull request is ready.",
    "undone": "Undone. The figures are put back within a couple of minutes.",
}


def key(item: dict) -> tuple:
    return tuple(str(item.get(part, "")) for part in PARTS)


def own_questions() -> list[dict]:
    pack = review.published()
    return review.spending_questions(review.effective(pack)) if pack else []


def waiting() -> int:
    return len(own_questions()) + len(others_waiting())


def ask_collector() -> tuple[dict | None, str]:
    if not collector_api.linked():
        return None, ""
    try:
        return collector_api.call(), ""
    except CollectorError as error:
        return None, str(error)


def others_waiting() -> list[dict]:
    """Everything else that needs an administrator, so it's all in one place."""
    latest = Build.objects.values("source").annotate(last=Max("id")).values("last")
    found = []
    for build in Build.objects.filter(id__in=latest, ok=False).order_by("source"):
        mapping = BY_SOURCE.get(build.source)
        if mapping is None and not build.source.startswith("lfr_"):
            continue
        found.append(
            {
                "title": mapping.title if mapping else lfr_title(build.source),
                "build": build,
                "mapping": mapping is not None,
            }
        )
    for pack in RulePack.objects.filter(state=RulePack.State.WAITING):
        found.append({"title": f"{pack.source.upper()} rules no. {pack.number}", "pack": pack})
    return found


def lfr_title(source: str) -> str:
    _, year, code = source.split("_", 2)
    return f"Council spending, {RETURNS.get(code, code)}, {year}"


def add_links(shown: list[dict]) -> None:
    """Point the evidence at this install's own copies of the files."""
    wanted = set()
    for draft in shown:
        for item in draft["questions"]:
            notes = [item.get("guidance"), *item.get("said", [])]
            notes += [option.get("guidance") for option in item["options"]]
            item["notes"] = [note for note in notes if isinstance(note, dict)]
            wanted |= {f"lfr_{note.get('year')}_guidance" for note in item["notes"]}
            if (place := item.get("place")) and item.get("years"):
                year = item.get("year") or item["years"][-1]
                blank = place.get("sheet") == lfr_form.SHEET
                item["book"] = f"lfr_{year}_{'form' if blank else item['code']}"
                item["book_title"] = f"{year} blank form" if blank else f"{year} workbook"
                item["where"] = f"row {place.get('row')}" if blank else (
                    f"sheet {place.get('sheet')}, row {place.get('row')}"
                )  # fmt: skip
                wanted.add(item["book"])
    saved = {}
    for pk, source, kind in (
        Snapshot.objects.filter(source__in=wanted)
        .order_by("ingested_at")
        .values_list("pk", "source", "encoding")
    ):
        saved[source] = pk, kind
    for draft in shown:
        for item in draft["questions"]:
            for note in item["notes"]:
                pk, kind = saved.get(f"lfr_{note.get('year')}_guidance", (None, ""))
                if pk and kind == "pdf":
                    note["link"] = f"{reverse('document', args=[pk])}#page={int(note['page'])}"
            if pk := saved.get(item.get("book"), (None,))[0]:
                item["workbook"] = reverse("original", args=[pk])


def drafts(own: list[dict], collector: dict | None) -> list[dict]:
    """What to show for each family: the collector's draft, this install's questions, or both."""
    found = []
    for draft in (collector or {}).get("drafts", []):
        if draft.get("family") not in TITLES:
            continue
        url = str(draft.get("url", ""))
        found.append(
            draft
            | {
                "title": TITLES[draft["family"]],
                "url": url if url.startswith("https://github.com/") else "",
                "busy": draft.get("state") in ("asked", "handed", "changed"),
                "collector": True,
            }
        )
    if own:
        shared = next((draft for draft in found if draft["family"] == "lfr"), None)
        if shared is None:
            found.append({"family": "lfr", "title": TITLES["lfr"], "questions": own})
        else:
            there = {key(item) for item in shared["questions"]}
            shared["questions"] += [item for item in own if key(item) not in there]
    return found


def pair_up(questions: list[dict]) -> dict[tuple, str]:
    """A suggestion for each question: the surest pairs first, and no answer used twice."""
    surest = {(key(q), str(o["id"])): o for q in questions for o in q["options"]}
    pairs = sorted(
        (
            (option["score"], key(item), str(option["id"]))
            for item in questions
            for option in item["options"]
            if option.get("score", 0) >= LIKELY
        ),
        reverse=True,
    )
    found, used = {}, set()
    for _, asked, answer in pairs:
        place = (*asked[:3], answer)
        if asked not in found and place not in used:
            found[asked] = f"same:{answer}"
            used.add(place)
    # A line that looks like part of a bigger one is for a person to settle.
    return {
        asked: answer
        for asked, answer in found.items()
        if not surest[asked, answer.removeprefix("same:")].get("part")
    }


def answers_in(post) -> list[dict]:
    """The questions the form answered. A question left on "Choose" isn't one."""
    found = []
    for name, value in post.items():
        if not name.startswith("answer:") or not value:
            continue
        number, (action, _, target) = name.removeprefix("answer:"), value.partition(":")
        found.append(
            {part: post.get(f"{part}:{number}", "") for part in ("code", "kind", "name")}
            | {
                "family": post.get("family", ""),
                "action": action,
                "target": target,
                "title": post.get(f"title:{number}", ""),
            }
        )
    return found


@never_cache
@admin_required
@require_http_methods(["GET", "POST"])
def names_page(request):
    errors, posted = [], {}
    pasted = request.POST.get("reply", "") if request.POST.get("action") == "fill" else None
    if request.method == "POST" and pasted is None:
        errors, said = act(request)
        if not errors:
            return redirect(f"{request.path}?done={said}")
        posted = {key(item): item for item in answers_in(request.POST)}
    collector, problem = ask_collector()
    settled = {key(item) for item in (collector or {}).get("choices", []) if item.get("evidence")}
    shown = drafts([item for item in own_questions() if key(item) not in settled], collector)
    add_links(shown)
    for draft in shown:
        reply = {}
        if pasted is not None and draft["family"] == request.POST.get("family"):
            reply, errors = ask_claude.read(pasted, draft["questions"])
            draft["filled"] = sum(bool(answer["answer"]) for answer in reply.values())
            draft["pasted"] = True
        draft["prompt"] = ask_claude.prompt(draft["title"], draft["questions"])
        suggested = pair_up(draft["questions"])
        for item in draft["questions"]:
            item["suggested"] = suggested.get(key(item), "")
            before = posted.get(key(item))
            chosen = f"same:{item['chosen']}" if item.get("chosen") else ""
            if before:
                chosen = f"{before['action']}:{before['target']}".rstrip(":")
            from_reply = reply.get(ask_claude.code_of(item), {})
            item["why"] = from_reply.get("why", "")
            item["selected"] = from_reply.get("answer") or chosen
            title = (before or from_reply).get("title")
            item["new_title"] = title or item["label"].split(" > ")[-1]
            item["parts"] = item["label"].split(" > ")
    choices = {
        (c.family, c.code, c.kind, c.name): {
            "action": c.action,
            "error": c.error,
            "evidence": c.evidence,
        }
        for c in NameChoice.objects.order_by("-pk")
    }
    for item in (collector or {}).get("choices", []):
        choices.setdefault(key(item), {**item, "error": ""})
    return render(
        request,
        "silver/names.html",
        {
            "drafts": shown,
            "others": others_waiting(),
            "linked": collector_api.linked(),
            "collector_problem": problem,
            "errors": errors,
            "done": MESSAGES.get(request.GET.get("done", ""), ""),
            "choices": [
                dict(zip(PARTS, found, strict=True)) | item for found, item in choices.items()
            ],
        },
        status=400 if errors and pasted is None else 200,
    )


def act(request) -> tuple[list[str], str]:
    """Do what the form asked, here and at the collector: (what went wrong, what to say)."""
    action = request.POST.get("action", "")
    if action == "undo":
        one = {part: request.POST.get(part, "") for part in PARTS}
        review.forget([one])
        if collector_api.linked():
            try:
                collector_api.call({"forget": [one]})
            except CollectorError as error:
                return [f"Undone here only. {error}"], ""
        return [], "undone"

    family, answers = request.POST.get("family", ""), answers_in(request.POST)
    mine = {key(item): item for item in own_questions()}
    here = [item for item in answers if key(item) in mine]
    to_collector = request.POST.get("collector") == "yes" and collector_api.linked()
    if action == "make" and (left := int(request.POST.get("asked") or 0) - len(answers)) > 0:
        return [f"{left} still need an answer. You can also save what you have for later."], ""
    if not to_collector and not here:
        return ["Choose an answer first. Someone may also have settled these already."], ""
    try:
        if to_collector:  # first, so a refusal changes nothing here
            ask = {"family": family, "action": action, "answers": answers}
            collector_api.call(ask)
        review.save(list(mine.values()), here, by=request.user.username)
    except (CollectorError, review.ChoiceError, ValueError) as error:
        return [str(error)], ""
    if to_collector:
        return [], "saved" if action == "save" else "making"
    return [], "loading"
