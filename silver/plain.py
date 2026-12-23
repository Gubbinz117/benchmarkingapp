"""Plain words for an indicator (user's pick): the first sentence of the publisher's own
description, without "This indicator measures", so a name like "CHN09" or "% of P1, P4 and P7
pupils achieving expected CFE level" says what it is. Only the publisher's words: never made up.
No Django."""

import re

OPENING = re.compile(
    r"^this indicator\s+(?:measures|calculates|calculated|records|shows|looks at|provides)"
    r"(?:\s+a\s+(?:measure|picture)\s+of)?,?\s*",
    re.IGNORECASE,
)
MOST = 180


def plain(description: str, title: str = "") -> str:
    """One sentence, or nothing when the description doesn't open with what the indicator is."""
    text = " ".join(str(description or "").split())
    if not OPENING.match(text):
        return ""
    sentence = re.split(r"(?<=[.!?])\s", OPENING.sub("", text, count=1), maxsplit=1)[0]
    sentence = sentence.rstrip(".").strip()
    if not sentence:
        return ""
    if len(sentence) > MOST:
        sentence = sentence[:MOST].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    sentence = sentence[0].upper() + sentence[1:]
    if sentence.casefold() == str(title).strip().rstrip(".").casefold():
        return ""
    return sentence
