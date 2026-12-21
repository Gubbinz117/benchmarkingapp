"""The New names page: what the rules don't know yet, and what it might be (docs/NAMES.md)."""

from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from accounts.access import admin_required

from . import collector_api, review
from .collector_api import CollectorError
from .models import NameChoice

TITLES = {"lfr": "Council spending", "lgbf": "LGBF"}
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
    return len(own_questions())


def ask_collector() -> tuple[dict | None, str]:
    if not collector_api.linked():
        return None, ""
    try:
        return collector_api.call(), ""
    except CollectorError as error:
        return None, str(error)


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
    return found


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
    if request.method == "POST":
        errors, said = act(request)
        if not errors:
            return redirect(f"{request.path}?done={said}")
        posted = {key(item): item for item in answers_in(request.POST)}
    collector, problem = ask_collector()
    shown = drafts(own_questions(), collector)
    for draft in shown:
        suggested = pair_up(draft["questions"])
        for item in draft["questions"]:
            item["suggested"] = suggested.get(key(item), "")
            before = posted.get(key(item))
            chosen = f"same:{item['chosen']}" if item.get("chosen") else ""
            if before:
                chosen = f"{before['action']}:{before['target']}".rstrip(":")
            item["selected"] = chosen
            item["new_title"] = (before or {}).get("title") or item["label"].split(" > ")[-1]
            item["parts"] = item["label"].split(" > ")
    choices = {
        (c.family, c.code, c.kind, c.name): {"action": c.action, "error": c.error}
        for c in NameChoice.objects.order_by("-pk")
    }
    for item in (collector or {}).get("choices", []):
        choices.setdefault(key(item), {"action": item.get("action"), "error": ""})
    return render(
        request,
        "silver/names.html",
        {
            "drafts": shown,
            "linked": collector_api.linked(),
            "collector_problem": problem,
            "errors": errors,
            "done": MESSAGES.get(request.GET.get("done", ""), ""),
            "choices": [
                dict(zip(PARTS, found, strict=True)) | item for found, item in choices.items()
            ],
        },
        status=400 if errors else 200,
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
