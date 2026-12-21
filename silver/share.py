"""Add the collector's saved files to the shared history (bronze/history.py).

Only the collector runs this, and only for the families in SHARE_HISTORY: what's uploaded is
public and can't be recalled. It only ever adds files, then a new index that lists them, so
an install reading at that moment still finds a whole one.
"""

import json
import logging

from bronze.history import FAMILIES, FORMAT, INDEX, newest_index, read_index
from bronze.models import Snapshot

logger = logging.getLogger(__name__)

KEEP_INDEXES = 3
ABOUT = {
    "lgbf": {
        "title": "LGBF files, every version since the collector started",
        "credit": "Local Government Benchmarking Framework, Improvement Service, from Spatial Hub "
        "(data.spatialhub.scot).",
        "licence": "Contains public sector information licensed under the Open Government "
        "Licence v3.0: https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/",
    }
}


def file_for(snapshot: Snapshot, file_format: str) -> str:
    when = f"{snapshot.ingested_at:%Y%m%dT%H%M%S}"
    return f"{snapshot.source}-{when}-{snapshot.sha256[:8]}.{file_format}.gz"


def unshared(family: str, versions: list[dict]) -> list[tuple[Snapshot, dict]]:
    """Saved versions that came after the shared ones. A collector set up again starts afresh."""
    last = {item["source"]: item for item in versions}  # oldest first, so the newest wins
    found = []
    for snapshot in Snapshot.objects.filter(source__in=FAMILIES[family]).order_by("ingested_at"):
        before = last.get(snapshot.source)
        when = snapshot.ingested_at.isoformat()
        if before and (before["sha256"] == snapshot.sha256 or when <= before["ingested_at"]):
            continue
        file_format = FAMILIES[family][snapshot.source].format
        item = {
            "source": snapshot.source,
            "ingested_at": when,
            "source_modified": snapshot.source_modified,
            "url": snapshot.url,
            "sha256": snapshot.sha256,
            "size": snapshot.size,
            "format": file_format,
            "file": file_for(snapshot, file_format),
        }
        last[snapshot.source] = item
        found.append((snapshot, item))
    return found


def publish(github, family: str) -> int:
    """Upload what isn't shared yet. Returns how many versions were added."""
    about = ABOUT[family]
    release = github.history(family) or github.start_history(
        family, about["title"], f"{about['credit']}\n\n{about['licence']}"
    )
    assets = github.assets(release)
    current = newest_index(assets)
    versions = read_index(github.asset(assets[current]), family) if current else []
    new = unshared(family, versions)
    if not new:
        return 0
    for snapshot, item in new:
        if left := assets.get(item["file"]):  # by an upload that was interrupted
            github.remove_asset(left)
        github.upload(release, item["file"], bytes(snapshot.original.content))
    index = {
        "format": FORMAT,
        "source": family,
        "credit": about["credit"],
        "licence": about["licence"],
        "versions": [*versions, *(item for _, item in new)],
    }
    content = json.dumps(index, indent=1).encode()
    read_index(content, family)  # never publish one that installs would refuse
    number = int(INDEX.match(current)[1]) + 1 if current else 1
    github.upload(release, f"index-{number}.json", content)
    for name, asset in assets.items():
        if (match := INDEX.match(name)) and int(match[1]) <= number - KEEP_INDEXES:
            github.remove_asset(asset)
    logger.info("Shared history: added %s versions of %s", len(new), family)
    return len(new)
