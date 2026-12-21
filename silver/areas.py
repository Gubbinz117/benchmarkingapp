"""Which area a source means: councils by any code or spelling, Scotland, and the rest.

Sources name councils in many ways (`S12000047`, `Fife`, `City of Edinburgh`, `Orkney`,
`Angus (c-n)`). Everything is stored under the LGBF's own name, so sources join on it.
Codes for health boards (`S08`) and partnerships (`S37`) are kept with their type, and any
other area (a landlord, a ward, `RA2704` for no council) is kept as the source gave it.
No Django here: `tidy.py` uses it, also in the flow sandbox.
"""

import json
import re
from functools import cache
from pathlib import Path

COUNCIL, SCOTLAND, HEALTH_BOARD, PARTNERSHIP, OTHER = (
    "council", "scotland", "health_board", "partnership", "other",
)  # fmt: skip
PREFIXES = {"S12": COUNCIL, "S92": SCOTLAND, "S08": HEALTH_BOARD, "S37": PARTNERSHIP}
CODE = re.compile(r"^S\d{8}$")
NOTE = re.compile(r"\s*(\([^)]*\)|\[[^\]]*\]|\*+)\s*")


@cache
def lookup() -> dict:
    return json.loads((Path(__file__).with_name("areas.json")).read_text())


def plain(name: str) -> str:
    """For comparing names: notes in brackets, case, `&` and punctuation don't matter."""
    text = NOTE.sub(" ", str(name)).casefold().replace("&", " and ")
    text = re.sub(r"\bcouncil\b|\bcomhairle nan\b", " ", text)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


@cache
def _names(extra: str) -> dict[str, str]:
    """Every plain spelling and code, to the LGBF's name. `extra` is a pack's spellings."""
    data, found = lookup(), {}
    for name, item in data["councils"].items():
        for spelling in (name, *item["spellings"]):
            found[plain(spelling)] = name
        for code in item["codes"]:
            found[code.casefold()] = name
    for name, spellings in json.loads(extra).items():
        if name in data["councils"]:
            for spelling in spellings:
                found.setdefault(plain(spelling), name)
    return found


@cache
def _groups() -> dict[str, str]:
    """Health boards' and partnerships' codes, to their names."""
    found = {}
    for item in lookup()["councils"].values():
        for kind in ("hscp", "health_board"):
            for code in item[kind]["codes"]:
                found[code] = item[kind]["name"]
    return found


def councils() -> list[str]:
    return list(lookup()["councils"])


def find(value: str, by: str = "name", spellings: dict | None = None) -> tuple[str, str, str]:
    """(area, its type, its official code or "") for a value a source gave."""
    text = " ".join(str(value).split())
    names = _names(json.dumps(spellings or {}, sort_keys=True))
    if CODE.match(text.upper()):
        code = text.upper()
        if code.casefold() in names:
            return names[code.casefold()], COUNCIL, code
        if code in lookup()["scotland"]["codes"]:
            return "Scotland", SCOTLAND, code
        return _groups().get(code, code), PREFIXES.get(code[:3], OTHER), code
    if by == "code":
        return text, OTHER, ""
    if (key := plain(text)) in names:
        name = names[key]
        return name, COUNCIL, lookup()["councils"][name]["codes"][-1]
    if key == "scotland" or key in {plain(s) for s in lookup()["scotland"].get("spellings", [])}:
        return "Scotland", SCOTLAND, lookup()["scotland"]["codes"][0]
    return text, OTHER, ""
