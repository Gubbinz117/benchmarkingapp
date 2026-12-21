"""Find what the government's guidance says about a line of the council spending forms.

The guidance describes most lines as "Name (Rows 53, 82 & 113): what to record". The row
numbers are the surest link, because they are that year's own form. Text only: the PDFs are
opened elsewhere (pdf_text.py).
"""

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cached_property

from .lfr_names import alike, words
from .lfr_sheet import plain

PLACE = re.compile(r"\((Rows?|Columns?|Cells?)\s+([^()]{1,120})\)")
AREA = re.compile(r"^\s*\d{1,2}\.\s+LFR\s+([A-Z0-9]{2})\s*:\s", re.MULTILINE)
CONTENTS = re.compile(r"\.{4,}")
SHORT_FORM = re.compile(r"((?:[A-Z][A-Za-z-]+\s+){2,6})\(([A-Z]{2,6})s?\)")
HEADING = re.compile(r"^\s*\d{1,2}\.(?:\d{1,2}\s+[A-Z]|\s+LFR\b)", re.MULTILINE)
ENDS = re.compile(r"[.;:!?)]\s*\n|\n\s*\n|\n\s*[•▪]|^\s*[•▪]|\bo\s(?=[A-Z])", re.MULTILINE)
LONGEST = 900  # characters of a description to show
TITLE = 180
LIKE = 0.6  # how alike a title must be when the row doesn't say
NEAR = 0.3  # and when it does

QUOTED = r"[‘'“\"]([^‘’'“”\"]{3,150})[’'”\"]"
ASIDE = r"\s*(?:\([^()]{1,80}\))?\s*,?\s*"
# Only plain statements that one line took another's place. Anything vaguer needs a person.
NEW_THEN_OLD = (
    re.compile(
        QUOTED + ASIDE + r"\(?(?:which was |was )?(?:previously|formerly)\s+"
        r"(?:called|known as|named|titled)\s+(?:the\s+)?" + QUOTED
    ),
    re.compile(QUOTED + ASIDE + r"(?:which )?(?:replacing|replaces)\s+(?:the\s+)?" + QUOTED),
)
OLD_THEN_NEW = (
    re.compile(
        QUOTED + ASIDE + r"(?:row |line |column )?(?:has been|was|is now)\s+"
        r"(?:renamed|renamed to|renamed as|replaced by|replaced with|called)\s+(?:the\s+)?" + QUOTED
    ),
)


@dataclass(frozen=True)
class Entry:
    """One described line."""

    area: str  # the return, such as "03"
    title: str
    kind: str  # "row", "column" or "cell"
    places: frozenset[str]
    start: int
    end: int


def numbers(kind: str, text: str) -> frozenset[str]:
    """The rows or columns in words such as "53, 82 & 113" or "56 to 69"."""
    found: set[str] = set()
    pattern = r"\d{1,3}" if kind == "row" else r"\b[A-Z]{1,2}\b"
    for first, last in re.findall(rf"({pattern})(?:\s*(?:to|-|–)\s*({pattern}))?", text):
        if kind == "row" and last and int(first) < int(last):
            found |= {str(number) for number in range(int(first), int(last) + 1)}
        else:
            found |= {first, last} - {""}
    return frozenset(found)


def column_letters(number: int) -> str:
    text = ""
    while number > 0:
        number, rest = divmod(number - 1, 26)
        text = chr(65 + rest) + text
    return text


class Guidance:
    def __init__(self, pages: Iterable[str]):
        self.starts, parts, at = [], [], 0
        for page in pages:
            page = re.sub(r"\A\s*\d{1,3}\s*\n", "", page) + "\n"  # its printed number
            self.starts.append(at)
            parts.append(page)
            at += len(page)
        self.text = "".join(parts)

    def page(self, at: int) -> int:
        """The page of the file, from 1, which is what a link needs."""
        return sum(1 for start in self.starts if start <= at)

    @cached_property
    def areas(self) -> list[tuple[int, str]]:
        found = []
        for match in AREA.finditer(self.text):
            line = self.text[match.start() :].lstrip().split("\n", 1)[0]
            if not CONTENTS.search(line):
                found.append((match.start(), match[1].lower()))
        return found

    def area(self, at: int) -> str:
        return next((code for start, code in reversed(self.areas) if start <= at), "")

    @cached_property
    def entries(self) -> list[Entry]:
        found = []
        for match in PLACE.finditer(self.text):
            begin = max(0, match.start() - TITLE)
            before = self.text[begin : match.start()]
            cut = max((end.end() for end in ENDS.finditer(before)), default=0)
            title = " ".join(before[cut:].split())
            title = re.sub(r"^\d{1,2}(?:\.\d{1,2})?\.?\s+", "", title)
            after = self.text[match.end() : match.end() + 80].split("\n")[0].strip()
            # In a sentence it's a mention, not the start of a description.
            if not title or not title[0].isupper() or not (after.startswith(":") or not after):
                continue
            kind = match[1].lower().rstrip("s")
            found.append((match, begin + cut, title, kind))
        starts = [start for _, start, _, _ in found] + [len(self.text)]
        return [
            Entry(
                self.area(start), title, kind, numbers(kind, match[2]), start,
                self.stop(match.end(), max(starts[number + 1], match.end())),
            )
            for number, (match, start, title, kind) in enumerate(found)
        ]  # fmt: skip

    def stop(self, start: int, end: int) -> int:
        """Where a description ends: at the next one, or the next numbered heading."""
        heading = HEADING.search(self.text, start, end)
        return heading.start() if heading else end

    def shown(self, start: int, end: int) -> str:
        text = " ".join(self.text[start:end].split())
        if len(text) > LONGEST:
            text = text[:LONGEST].rsplit(" ", 1)[0] + " …"
        return text

    def describe(self, area: str, name: str, row: int = 0, column: int = 0) -> dict | None:
        """The description of a line, by its place in this year's form or by its name."""
        last, best = plain(name.split(" > ")[-1]), None
        for entry in self.entries:
            if entry.area != area[:2]:
                continue
            here = (row and entry.kind == "row" and str(row) in entry.places) or (
                column and entry.kind == "column" and column_letters(column) in entry.places
            )
            likeness = max(alike(plain(entry.title), last), contained(plain(entry.title), last))
            if likeness < (NEAR if here else LIKE):
                continue
            if not here and f" {last} " not in f" {plain(entry.title)} ":
                continue  # "home care" isn't "care homes"
            # The narrowest range is the line's own; a wide one is its section.
            rank = (bool(here), likeness, -len(entry.places))
            if best is None or rank > best[0]:
                best = rank, entry
        if best is None:
            return None
        (placed, _, _), entry = best
        return {
            "page": self.page(entry.start),
            "text": self.shown(entry.start, entry.end),
            "by": "place" if placed else "name",
        }

    @cached_property
    def replacements(self) -> list[tuple[str, str, int, int]]:
        """(new name, old name, start, end) for each plain statement that one replaced another."""
        found = []
        for patterns, new, old in ((NEW_THEN_OLD, 1, 2), (OLD_THEN_NEW, 2, 1)):
            for pattern in patterns:
                for match in pattern.finditer(self.text):
                    names = plain(match[new]), plain(match[old])
                    if all(names) and names[0] != names[1]:
                        found.append((*names, match.start(), match.end()))
        return found

    @cached_property
    def short_forms(self) -> dict[str, set[str]]:
        """What the document's own abbreviations stand for: "Integration Joint Board (IJB)"."""
        found: dict[str, set[str]] = {}
        for match in SHORT_FORM.finditer(self.text):
            letters = match[2].casefold()
            whole = plain(match[1]).split()[-len(letters) :]
            if "".join(word[0] for word in whole) == letters:
                found.setdefault(letters, set()).add(" ".join(whole))
        return found

    def same_name(self, one: str, other: str) -> bool:
        """Whether two names have the same words, once abbreviations are spelled out."""

        def counted(name: str) -> Counter:
            # "From" and "to" stay: they're the difference between income and spending.
            found = [word for word in name.split() if word not in ("the", "of", "and")]
            return Counter(w[:-1] if w.endswith("s") and len(w) > 3 else w for w in found)

        def spelled(name: str) -> list[Counter]:
            ways = [plain(name)]
            for short, meanings in self.short_forms.items():
                pattern = re.compile(rf"\b{short}s?\b")
                ways += [pattern.sub(m, way) for way in ways for m in meanings if short in way]
            return [counted(way) for way in ways]

        return any(a == b for a in spelled(one) for b in spelled(other))

    def replaced(self, name: str) -> list[dict]:
        """What the guidance says this line replaced: old names, each with its sentence."""
        last = plain(name.split(" > ")[-1])
        return [
            {"old": old, "page": self.page(start), "text": self.sentence(start, end)}
            for new, old, start, end in self.replacements
            if self.same_name(new, last)
        ]

    def sentence(self, start: int, end: int) -> str:
        before = list(re.finditer(r"[.:]\s+(?=[A-Z‘'“])", self.text[max(0, start - 400) : start]))
        begin = max(0, start - 400) + before[-1].end() if before else max(0, start - 200)
        after = re.search(r"\.\s", self.text[end : end + 300])
        return " ".join(self.text[begin : end + (after.start() + 1 if after else 60)].split())


def contained(title: str, name: str) -> float:
    """Near 1 when one name holds the other whole, as in "home care" and "total home care"."""
    a, b = words(title), words(name)
    small, big = (a, b) if a.total() <= b.total() else (b, a)
    if small.total() < 2 or small - big:
        return 0.0
    return 0.5 + 0.5 * small.total() / big.total()
