"""Add the collector's saved files to the shared history (bronze/history.py).

Only the collector runs this, and only for the families in SHARE_HISTORY: what's uploaded is
public and can't be recalled. It only ever adds files, then a new index that lists them, so
an install reading at that moment still finds a whole one.
"""

import hashlib
import json
import logging
import time

from bronze.history import FAMILIES, FORMAT, INDEX, MAX_INDEX, file_name, newest_index, read_index
from bronze.models import Snapshot

logger = logging.getLogger(__name__)

KEEP_INDEXES = 3
PAUSE = 1  # seconds: GitHub refuses more than about 80 uploads a minute
OGL = (
    "Contains public sector information licensed under the Open Government "
    "Licence v3.0: https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/"
)
ABOUT = {
    "lgbf": {
        "title": "LGBF files, every version since the collector started",
        "credit": "Local Government Benchmarking Framework, Improvement Service, from Spatial Hub "
        "(data.spatialhub.scot).",
        "licence": OGL,
    },
    "lfr": {
        "title": "Council spending workbooks, every version since the collector started",
        "credit": "Local Financial Returns, Scottish Local Government Finance Statistics, Scottish "
        "Government (www.gov.scot). Crown copyright. Workbooks only.",
        "licence": OGL,
    },
}
# The other sources' publishers state no other terms than these. Ask the user before a source's
# first upload (CLAUDE.md), and say where its terms are less clear.
OWN_TERMS = {
    "ccr": "Reports made by Scotland's councils under their climate change reporting duties, as "
    "published by the Sustainable Scotland Network. Re-use is on the publisher's terms.",
}

# Never shared, even when named: their files hold personal details that may have to be removed
# (bronze/removal.py), and a published copy couldn't be.
NEVER = {"ci": "The Care Inspectorate's files name services' managers and give their contacts."}


def about(family: str) -> dict:
    """What a family's release says about its files: whose they are and the terms."""
    if family in ABOUT:
        return ABOUT[family]
    title = FAMILIES[family].title
    return {
        "title": f"{title}: files, every version since the collector started",
        "credit": f"{title}. Files as published.",
        "licence": OWN_TERMS.get(family, OGL),
    }


def unshared(family: str, versions: list[dict]) -> list[tuple[Snapshot, dict]]:
    """Saved versions that came after the shared ones. A collector set up again starts afresh."""
    last = {item["source"]: item for item in versions}  # oldest first, so the newest wins
    found = []
    for snapshot in FAMILIES[family].saved().order_by("ingested_at"):
        before = last.get(snapshot.source)
        when = snapshot.ingested_at.isoformat()
        if before and (before["sha256"] == snapshot.sha256 or when <= before["ingested_at"]):
            continue
        file_format = FAMILIES[family].format_of(snapshot)
        item = {
            "source": snapshot.source,
            "ingested_at": when,
            "source_modified": snapshot.source_modified,
            "url": snapshot.url,
            "sha256": snapshot.sha256,
            "size": snapshot.size,
            "format": file_format,
        }
        item["file"] = file_name(item)
        last[snapshot.source] = item
        found.append((snapshot, item))
    return found


def upload(github, release: dict, name: str, content: bytes) -> None:
    """Upload, trying again after GitHub's passing faults. A failed upload can leave a half file
    under the name, which must go before the name can be used again."""
    from .github import ATTEMPTS, FAULTS, WAIT, GitHubError

    for attempt in range(1, ATTEMPTS + 1):
        try:
            return github.upload(release, name, content)
        except GitHubError as error:
            if error.status not in FAULTS or attempt == ATTEMPTS:
                raise
        time.sleep(WAIT * attempt)
        if left := github.assets(release).get(name):
            github.remove_asset(left)


def publish(github, family: str) -> int:
    """Upload what isn't shared yet. Returns how many versions were added."""
    if family in NEVER:
        raise ValueError(f"{family} is never shared: {NEVER[family]}")
    said = about(family)
    release = github.history(family) or github.start_history(
        family, said["title"], f"{said['credit']}\n\n{said['licence']}"
    )
    assets = github.assets(release)
    current = newest_index(assets)
    versions = read_index(github.asset(assets[current], MAX_INDEX), family) if current else []
    new = unshared(family, versions)
    if not new:
        return 0
    for snapshot, item in new:
        content = bytes(snapshot.original.content)
        if left := assets.get(item["file"]):  # by an upload that was interrupted
            if left.get("digest") == f"sha256:{hashlib.sha256(content).hexdigest()}":
                continue
            github.remove_asset(left)
        upload(github, release, item["file"], content)
        time.sleep(PAUSE)
    index = {
        "format": FORMAT,
        "source": family,
        "credit": said["credit"],
        "licence": said["licence"],
        "versions": [*versions, *(item for _, item in new)],
    }
    content = json.dumps(index, indent=1).encode()
    read_index(content, family)  # never publish one that installs would refuse
    number = int(INDEX.match(current)[1]) + 1 if current else 1
    upload(github, release, f"index-{number}.json", content)
    for name, asset in assets.items():
        if (match := INDEX.match(name)) and int(match[1]) <= number - KEEP_INDEXES:
            github.remove_asset(asset)
    logger.info("Shared history: added %s versions of %s", len(new), family)
    return len(new)
