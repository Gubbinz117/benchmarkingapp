"""Look for changes in the published files that the newest rule pack doesn't cover.

Run daily by the collector (docs/COLLECTOR.md), with a database of its own: never in the
app, as it replaces the rule packs in use. Without --propose it only says what it
found. See docs/datasets/rule-packs.md.
"""

import hashlib
import json
import logging
import os
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from accounts.outbox import notify, send_waiting
from bronze import lfr
from bronze.ingest import fetch, fetch_resources, ingest_source
from bronze.parse import NotTheFile
from bronze.sources import SOURCES
from bronze.storage import compact
from silver import packs, propose, share, watch
from silver.github import GitHub
from silver.models import RulePack

logger = logging.getLogger(__name__)

UNREACHABLE = timedelta(days=7)
STILL_WATCHING = timedelta(days=7)


class Memory(dict):
    """What the watcher remembers between runs, beside its database."""

    def __init__(self):
        self.path = Path(settings.DATA_DIR) / "watch.json"
        super().__init__(json.loads(self.path.read_text()) if self.path.exists() else {})

    def save(self) -> None:
        part = self.path.with_suffix(".part")
        part.write_text(json.dumps(self, indent=1))
        os.replace(part, self.path)


class Command(BaseCommand):
    help = "Look for changes in the published files that no rule pack covers yet."

    def add_arguments(self, parser):
        parser.add_argument(
            "--propose", action="store_true", help="push the draft and open a pull request"
        )

    def handle(self, *args, propose, **options):
        self.memory, self.now, self.told = Memory(), timezone.now(), False
        self.github = (
            GitHub(settings.PACKS_REPO, settings.GH_TOKEN) if settings.PACKS_REPO else None
        )
        if propose and not (self.github and settings.GH_TOKEN):
            raise CommandError("Set PACKS_REPO and GH_TOKEN to open pull requests.")
        try:
            failed = [name for name in packs.WATCHED if not self.watch(name, propose)]
            compact()
            if settings.COLLECT_SPENDING and not self.save_spending():
                failed.append("lfr")
            if propose:
                failed += [name for name in settings.SHARE_HISTORY if not self.share(name)]
            self.still_watching()
        finally:
            self.memory.save()
            if settings.NTFY_URL:
                send_waiting()
        if failed:
            raise CommandError("Some files couldn't be read or shared. Trying again later.")

    def tell(self, title: str, message: str) -> None:
        self.stdout.write(f"{title}: {message}")
        notify(title, message)
        self.told = True

    def watch(self, name: str, propose_it: bool) -> bool:
        """Check one family of files. Return False if any couldn't be fetched."""
        base = self.newest_rules(name)
        newest = base["number"]

        draft = watch.draft_for(name, base)
        reached = self.fetch_all(name, draft)
        for key in packs.SOURCES[name]:
            watch.compare_saved(draft, key)
        if not draft.findings and (problem := packs.try_pack(base)[0]):
            draft.add(packs.SOURCES[name][0], watch.plain(problem, 300), "", proved=False)
        if not draft.findings:
            self.stdout.write(f"{name}: rules no. {newest} cover every file")
            return reached
        watch.finish(draft, base, f"{self.now:%Y-%m-%d}")
        for finding in draft.findings:
            mark = "settled" if finding.proved else "NOT SETTLED"
            self.stdout.write(f"{finding.source}: {mark}: {finding.what}. {finding.evidence}")
        for problem in draft.problems:
            self.stdout.write(f"FAILED TEST: {problem}")
        if propose_it:
            self.offer(name, draft)
        return reached

    def save_spending(self) -> bool:
        """Keep every version of the council spending workbooks. Their rules aren't watched yet."""
        check = lfr.ingest()
        if check.outcome == check.Outcome.FAILED:
            self.unreachable("lfr", "files")
            return False
        self.reached("lfr", "files")
        self.stdout.write(f"lfr: {check.detail or 'no new files'}")
        return True

    def share(self, name: str) -> bool:
        """Add new versions to the shared history. Return False if it has to be tried again."""
        failing = self.memory.setdefault("share_failed", {})
        try:
            added = share.publish(self.github, name)
        except Exception:
            logger.exception("Couldn't add to the shared history")
            if not failing.get(name):  # once, not at every try
                self.tell(f"Can't share {name.upper()} history", "See the collector's log.")
            failing[name] = True
            return False
        failing.pop(name, None)
        self.stdout.write(f"{name}: {added} versions added to the shared history")
        return True

    def newest_rules(self, name: str) -> dict:
        """The newest pack on GitHub's main, even if this image is older, now in use here."""
        number, content = packs.built_in(name)[0]
        if self.github and (newest := self.github.newest_pack(name)) > number:
            number, content = newest, self.github.pack(name, newest)
        try:
            base = packs.load(content, name, number)
            too_new = base["engine"] > packs.ENGINE
        except packs.PackError:
            too_new = True
        if too_new:
            if self.memory.get("too_new") != number:
                self.memory["too_new"] = number
                self.tell("The collector needs updating", "It can't read the newest rules.")
            raise CommandError(f"This version can't read {name} rules no. {number}")
        RulePack.objects.filter(source=name).delete()
        RulePack.objects.create(
            source=name, number=number, content=base, sha256=packs.digest(content),
            origin="collector", state=RulePack.State.ACTIVE,
        )  # fmt: skip
        return base

    def offer(self, name: str, draft) -> None:
        done = propose.offer(self.github, draft, self.memory.setdefault("proposals", {}))
        self.stdout.write(f"Pull request: {done.state} {done.url}")
        label = f"{name.upper()} rules no. {draft.content['number']}"
        if done.state == "left alone":
            self.tell(f"{label} need another look", "The files changed again. Ask Claude.")
        elif done.state != "same" and draft.ready:
            self.tell(
                f"{label} are ready", "The files' layout changed. Merge the pull request on GitHub."
            )
        elif done.state != "same":
            self.tell(
                f"{label} need Claude", "The files changed in a way that can't be settled alone."
            )

    def fetch_all(self, name: str, draft) -> bool:
        """Save every new version. Files that can't be found or read go in the draft."""
        try:
            resources = fetch_resources()
        except Exception:
            logger.exception("Couldn't read the list of files")
            self.unreachable(name, "list")
            return False
        self.reached(name, "list")
        reached = True
        for source in (s for s in SOURCES if s.key in packs.SOURCES[name]):
            try:
                resource = watch.locate(source, resources, draft)
                resource = resource or watch.find_moved(source, resources, draft)
                if resource is None:
                    draft.add(source.key, "The file is no longer listed", "", proved=False)
                    continue
                try:
                    ingest_source(source, resource, self.now)
                except NotTheFile:
                    raise
                except ValueError as error:
                    self.keep_unread(source, resource)
                    reason = f"The file can't be read: {watch.plain(str(error), 200)}"
                    draft.add(source.key, reason, "", proved=False)
            except Exception:
                logger.exception("Couldn't fetch %s", source.key)
                self.unreachable(name, source.key)
                reached = False
            else:
                self.reached(name, source.key)
        self.new_files(name, resources, draft)
        return reached

    def keep_unread(self, source, resource) -> None:
        """Keep a file the reader can't open, so its rules can be worked out from it."""
        content = fetch(resource["url"])
        folder = Path(settings.DATA_DIR) / "unread"
        folder.mkdir(exist_ok=True)
        stamp = hashlib.sha256(content).hexdigest()[:16]
        (folder / f"{source.key}-{stamp}.{source.format}").write_bytes(content)

    def new_files(self, name: str, resources: dict, draft) -> None:
        used = {spec["resource_id"] for spec in draft.content["files"].values()}
        seen = self.memory.setdefault("files", {}).get(name)
        self.memory["files"][name] = sorted(resources)
        if seen is None:
            return
        for key, resource in resources.items():
            if key in used or key in seen:
                continue
            self.stdout.write(f"New file: {watch.quoted(resource.get('name', ''))}")
            self.tell(f"{name.upper()} has a new file", "Ask Claude whether the app should use it.")

    def unreachable(self, name: str, key: str) -> None:
        away = self.memory.setdefault("unreachable", {})
        entry = away.setdefault(f"{name} {key}", {"since": self.now.isoformat(), "told": False})
        since = timezone.datetime.fromisoformat(entry["since"])
        if not entry["told"] and self.now - since >= UNREACHABLE:
            entry["told"] = True
            self.tell(f"Can't check {name.upper()} for new files", "It has failed for a week.")

    def reached(self, name: str, key: str) -> None:
        self.memory.setdefault("unreachable", {}).pop(f"{name} {key}", None)

    def still_watching(self) -> None:
        """Weekly, so that silence never hides a watcher that stopped."""
        last = self.memory.get("last_notice")
        due = not last or self.now - timezone.datetime.fromisoformat(last) >= STILL_WATCHING
        if due and not self.told:
            self.tell("Still watching", "The published files are checked every day.")
        if self.told:
            self.memory["last_notice"] = self.now.isoformat()
