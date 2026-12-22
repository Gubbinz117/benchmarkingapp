"""The collector's draft rules: what waits for a person, and what they said. See review.py.

The web process only writes down what was asked. The collector's own loop makes the rules and
talks to GitHub, so the process that listens on the network never has the token.
"""

from bronze import removal

from . import review
from .models import NameChoice, RuleDraft

ACTIONS = ("save", "make", "hand over")


def questions(family: str) -> list[dict]:
    if family == "lfr":
        pack = review.published()
        return review.spending_questions(review.effective(pack)) if pack else []
    draft = RuleDraft.objects.filter(family=family).first()
    return draft.questions if draft else []


def state() -> dict:
    return {
        "drafts": [
            {
                "family": draft.family,
                "number": draft.number,
                "state": draft.state,
                "url": draft.url,
                "findings": draft.findings,
                "problems": draft.problems,
                "questions": questions(draft.family),
            }
            for draft in RuleDraft.objects.order_by("family")
        ],
        "choices": list(
            NameChoice.objects.order_by("pk").values(
                "family", "code", "kind", "name", "action", "evidence"
            )
        ),
    }


def answer(data: dict) -> None:
    """Keep the answers, then ask the loop to make the rules, or to hand them over as they are."""
    action, family = data.get("action"), data.get("family")
    if "remove" in data:  # the app's removal list (bronze/removal.py)
        try:
            removal.take(data["remove"])
        except removal.RemovalError as error:
            raise review.ChoiceError(str(error)) from error
        return
    if keys := data.get("forget"):
        review.forget(keys)
        RuleDraft.objects.filter(family__in={key.get("family") for key in keys}).update(
            state=RuleDraft.State.CHANGED
        )
        return
    if action not in ACTIONS or family not in review.FAMILIES:
        raise review.ChoiceError("The collector doesn't know how to do that.")
    draft = RuleDraft.objects.filter(family=family).first()
    if draft is None:
        raise review.ChoiceError("There are no draft rules any more. Look again.")
    if draft.state in (RuleDraft.State.ASKED, RuleDraft.State.HANDED):
        raise review.ChoiceError("The collector is making these rules now. Look again in a while.")
    asked = questions(family)
    answers = data.get("answers", [])
    given = {(a.get("code"), a.get("kind"), a.get("name")) for a in answers}
    left = [q for q in asked if (q["code"], q["kind"], q["name"]) not in given]
    if action == "make" and left:
        raise review.ChoiceError(f"{len(left)} still need an answer.")
    review.save(asked, answers)
    if action != "save":
        draft.state = RuleDraft.State.ASKED if action == "make" else RuleDraft.State.HANDED
        draft.save()
