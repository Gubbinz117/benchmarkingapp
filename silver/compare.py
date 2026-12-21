"""What one council is compared with: Scotland, its family group, people's own groups, councils.

No Django. Figures come in as {(council, key): value}, where keys are periods (or LGBF years)
in order. Every comparison is a series over the same keys, with a label that says what it is:
a figure the publisher gave (Scotland, family group), or a median we worked out, of how many.
"""

from dataclasses import dataclass, field
from statistics import median

MOST = 5  # groups and councils at once: more lines can't be told apart


@dataclass
class Series:
    label: str
    kind: str  # council, scotland, family, group or other
    values: list  # one per key, None where there's no figure
    note: str = ""
    slot: int = 0  # groups and councils: their colour, in the order they were added


@dataclass
class Choice:
    """Read from the page's address: `with=scotland&with=family&with=g3&with=cFife`."""

    scotland: bool = True
    family: bool = False
    groups: list = field(default_factory=list)  # (id, name, councils)
    councils: list = field(default_factory=list)

    @classmethod
    def read(cls, tokens: list[str], groups: dict, known: set[str], council: str) -> Choice:
        choice = cls(scotland="scotland" in tokens, family="family" in tokens)
        for token in tokens:
            if len(choice.groups) + len(choice.councils) >= MOST:
                break
            if token[:1] == "g" and token[1:].isdigit() and int(token[1:]) in groups:
                if (found := groups[int(token[1:])]) not in choice.groups:
                    choice.groups.append(found)
            elif token[:1] == "c" and token[1:] in known and token[1:] != council:
                if token[1:] not in choice.councils:
                    choice.councils.append(token[1:])
        return choice

    def tokens(self) -> list[str]:
        found = ["scotland"] if self.scotland else []
        found += ["family"] if self.family else []
        return (
            found + [f"g{pk}" for pk, _, _ in self.groups] + [f"c{name}" for name in self.councils]
        )

    def without(self, token: str) -> list[str]:
        return [t for t in self.tokens() if t != token]

    def full(self) -> bool:
        return len(self.groups) + len(self.councils) >= MOST


def middle(figures: dict, members, keys) -> tuple[list, list[int]]:
    """The median of the members' figures for each key, and how many it's of."""
    values, counts = [], []
    for key in keys:
        found = [figures[m, key] for m in members if figures.get((m, key)) is not None]
        values.append(median(found) if found else None)
        counts.append(len(found))
    return values, counts


def of(counts: list[int]) -> str:
    seen = sorted({c for c in counts if c})
    if not seen:
        return ""
    return f"median of {seen[0]}" if len(seen) == 1 else f"median of {seen[0]} to {seen[-1]}"


def series(
    council: str,
    keys: list,
    figures: dict,
    choice: Choice,
    scotland: tuple[str, list] | None = None,
    family: tuple[str, list] | None = None,
) -> list[Series]:
    """The council's series, then what it's compared with, in a fixed order.

    `scotland` and `family` are the publisher's own figures, (label, values), when it gave them.
    Without them Scotland is the median of every council with a figure, and says so.
    """
    found = [Series(council, "council", [figures.get((council, k)) for k in keys])]
    if choice.scotland:
        if scotland and any(v is not None for v in scotland[1]):
            found.append(Series(scotland[0], "scotland", list(scotland[1])))
        else:
            everyone = sorted({area for area, _ in figures})
            values, counts = middle(figures, everyone, keys)
            found.append(Series(f"Scotland, {of(counts)}", "scotland", values))
    if choice.family and family and any(v is not None for v in family[1]):
        found.append(Series(family[0], "family", list(family[1])))
    for slot, (_, name, members) in enumerate(choice.groups):
        values, counts = middle(figures, members, keys)
        found.append(Series(f"{name}, {of(counts) or 'no figures'}", "group", values, slot=slot))
    for slot, name in enumerate(choice.councils, start=len(choice.groups)):
        found.append(Series(name, "other", [figures.get((name, k)) for k in keys], slot=slot))
    return found


def within(keys: list, start: int | None, end: int | None) -> list:
    """The keys whose first year is in the range."""
    return [k for k in keys if (start is None or int(k[:4]) >= start)
            and (end is None or int(k[:4]) <= end)]  # fmt: skip
