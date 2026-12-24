"""Look for changes in the published files that the newest rule pack doesn't cover.

Run daily by the collector (docs/COLLECTOR.md), with a database of its own: never in the
app, as it replaces the rule packs in use. Without --propose it only says what it
found. See docs/datasets/rule-packs.md.
"""

import copy
import dataclasses
import hashlib
import json
import logging
import os
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.outbox import notify, send_waiting
from bronze import lfr, public
from bronze.history import FAMILIES
from bronze.ingest import fetch, fetch_resources, ingest_source
from bronze.models import Snapshot
from bronze.parse import NotTheFile
from bronze.sources import SOURCES
from bronze.storage import compact
from silver import (
    collector_api,
    cost_checks,
    lfr_names,
    packs,
    propose,
    review,
    share,
    spending,
    watch,
    watch_tables,
)
from silver import lfr as lfr_rules
from silver.github import GitHub
from silver.models import NameChoice, RuleDraft, RulePack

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


def shared() -> list[str]:
    """The families SHARE_HISTORY names. "all" leaves out sources whose terms are unclear
    (`share.OWN_TERMS`): those are shared only when named. Some never are (`share.NEVER`)."""
    chosen = set(settings.SHARE_HISTORY)
    every = [name for name in FAMILIES if name not in share.OWN_TERMS]
    return [name for name in FAMILIES if name not in share.NEVER
            and (name in chosen or ("all" in chosen and name in every))]  # fmt: skip


def watched() -> list[str]:
    """The LGBF, and the other sources COLLECT_SOURCES names."""
    chosen = set(settings.COLLECT_SOURCES)
    return [name for name in packs.WATCHED
            if name == "lgbf" or "all" in chosen or name in chosen]  # fmt: skip


class Command(BaseCommand):
    help = "Look for changes in the published files that no rule pack covers yet."

    def add_arguments(self, parser):
        parser.add_argument(
            "--propose", action="store_true", help="push the draft and open a pull request"
        )
        parser.add_argument(
            "--only", choices=("lfr", *packs.WATCHED), help="look at one family's rules"
        )

    def handle(self, *args, propose, only=None, **options):
        self.memory, self.now, self.told = Memory(), timezone.now(), False
        logger.info(
            "Check started: %s, process %s; remembers failed shares: %s",
            f"only {only}" if only else "everything",
            os.getpid(),
            sorted(self.memory.get("share_failed", {})) or "none",
        )
        self.github = (
            GitHub(settings.PACKS_REPO, settings.GH_TOKEN) if settings.PACKS_REPO else None
        )
        if propose and not (self.github and settings.GH_TOKEN):
            raise CommandError("Set PACKS_REPO and GH_TOKEN to open pull requests.")
        if unknown := set(settings.SHARE_HISTORY) - {"all", "none", *FAMILIES}:
            raise CommandError(f"SHARE_HISTORY names no source called {', '.join(sorted(unknown))}")
        if unknown := set(settings.COLLECT_SOURCES) - {"all", "none", *packs.TABLES}:
            raise CommandError(
                f"COLLECT_SOURCES names no source called {', '.join(sorted(unknown))}"
            )
        # With a link to the app, a person sees every draft before it's offered (docs/NAMES.md).
        self.reviewed = propose and collector_api.is_linked()
        try:
            if only:
                failed = [] if self.look_at(only, propose) else [only]
                return
            failed = [name for name in watched() if not self.watch(name, propose)]
            compact()
            if settings.COLLECT_SPENDING and not self.save_spending():
                failed.append("lfr")
            if settings.COLLECT_SPENDING:
                self.names(propose)
            if propose:
                failed += [name for name in shared() if not self.share(name)]
            self.still_watching()
        finally:
            try:
                self.memory.save()
            except Exception:
                logger.exception("Couldn't save what the check remembers, so it may tell again")
                raise
            logger.info(
                "Check finished; remembers failed shares: %s",
                sorted(self.memory.get("share_failed", {})) or "none",
            )
            if settings.NTFY_URL:
                send_waiting()
        if failed:
            raise CommandError(
                f"Couldn't read or share: {', '.join(sorted(set(failed)))}. Trying again later."
            )

    def look_at(self, name: str, propose_it: bool) -> bool:
        return self.names(propose_it) if name == "lfr" else self.watch(name, propose_it)

    def tell(self, title: str, message: str) -> None:
        self.stdout.write(f"{title}: {message}")
        notify(title, message)
        self.told = True

    def watch(self, name: str, propose_it: bool) -> bool:
        """Check one family of files. Return False if any couldn't be fetched."""
        base = self.newest_rules(name)
        newest = base["number"]

        chosen = NameChoice.objects.filter(family=name)
        chosen = {(item.code, item.kind, item.name): item.target for item in chosen}
        if name in packs.TABLES:
            # The other sources: saved by their finders, then each table read with the newest
            # rules and compared with the version before (watch_tables.py).
            draft = watch_tables.draft_for(base, chosen)
            reached = self.save_public(name)
            watch_tables.compare_all(draft)
        else:
            draft = watch.draft_for(name, base, chosen)
            reached = self.fetch_all(name, draft)
            for key in packs.SOURCES[name]:
                watch.compare_saved(draft, key)
            if not draft.findings and (problem := packs.try_pack(base)[0]):
                draft.add(packs.SOURCES[name][0], watch.plain(problem, 300), "", proved=False)
        if not draft.findings:
            self.stdout.write(f"{name}: rules no. {newest} cover every file")
            if reached:
                RuleDraft.objects.filter(family=name).delete()
                NameChoice.objects.filter(family=name).delete()
            return reached
        finish = watch_tables.finish if name in packs.TABLES else watch.finish
        finish(draft, base, f"{self.now:%Y-%m-%d}")
        self.report(draft)
        if self.reviewed:
            self.hold(name, draft)
        elif propose_it:
            self.offer(name, draft)
        return reached

    def report(self, draft) -> None:
        for finding in draft.findings:
            mark = "settled" if finding.proved else "NOT SETTLED"
            self.stdout.write(f"{finding.source}: {mark}: {finding.what}. {finding.evidence}")
        for problem in draft.problems:
            self.stdout.write(f"FAILED TEST: {problem}")

    def names(self, propose_it: bool) -> bool:
        """Look for names in the council spending workbooks that the newest rules don't know."""
        base = self.newest_rules("lfr")
        review.settle_waiting(base)
        pack, unread = review.effective(base), []
        read_before, rules = self.memory.setdefault("read", {}), packs.pack_hash(pack)
        for snapshot in self.workbooks(pack):
            mark = [snapshot.sha256, rules]
            if read_before.get(snapshot.source) == mark:
                continue
            try:
                review.look(snapshot, pack, spending.read_version(snapshot, pack))
            except Exception:  # one workbook must not stop the others
                logger.exception("Couldn't read %s", snapshot.source)
                unread.append(snapshot.source)
                continue
            read_before[snapshot.source] = mark
        for snapshot in self.forms():
            mark = [snapshot.sha256, rules, len(read_before)]
            if read_before.get(snapshot.source) != mark:
                try:
                    review.look_at_form(snapshot, pack)
                    read_before[snapshot.source] = mark
                except Exception:
                    logger.exception("Couldn't read %s", snapshot.source)
        if self.reviewed and review.settle_from_guidance(pack):
            review.settle_waiting(base)
            pack = review.effective(base)

        draft = watch.Draft(copy.deepcopy(pack) | {"number": base["number"] + 1})
        for choice in NameChoice.objects.filter(family="lfr").order_by("pk"):
            what = f"{watch.quoted(choice.name.split(' > ')[-1])}"
            why = watch.plain(choice.evidence, 600) or watch.CHOSEN
            if choice.error:
                draft.add(choice.code, f"{what}: the answer can't be used", choice.error, False)
            elif choice.action == lfr_names.SAME:
                items = getattr(lfr_rules.Rules(pack, choice.code), choice.kind)
                title = items.get(choice.target, {}).get("title", choice.target)
                draft.add(choice.code, f"{what} is {watch.quoted(title)}", why)
            elif choice.action == lfr_names.NEW:
                draft.add(choice.code, f"{what} is new", why)
            else:
                draft.add(choice.code, f"{what} is left out", why)
        for item in review.spending_questions(pack):
            what = f"Not known: {watch.quoted(item['label'].split(' > ')[-1])}"
            draft.add(item["code"], what, f"In {', '.join(item['years'])}.", proved=False)
        for source in unread:
            draft.add(source.split("_", 2)[2], f"{source} can't be read", "", proved=False)
        if not draft.findings:
            self.stdout.write(f"lfr: rules no. {base['number']} know every name")
            RuleDraft.objects.filter(family="lfr").delete()
            return True
        watch.explain(draft, f"{self.now:%Y-%m-%d}")
        asked = RuleDraft.objects.filter(family="lfr", state__in=("asked", "handed")).exists()
        # Nothing to ask anyone: test it now. A person still merges the pull request.
        choices = NameChoice.objects.filter(family="lfr")
        by_itself = self.reviewed and draft.ready and not choices.filter(evidence="").exists()
        if asked or by_itself:
            draft.problems = self.test_names(draft, base)
        self.report(draft)
        if self.reviewed:
            self.hold("lfr", draft, by_itself)
        elif self.memory.get("names") != (sign := propose.signature(draft)):
            self.memory["names"] = sign
            self.tell("Council spending has new names", "Ask Claude to add them to the rules.")
        return True

    def workbooks(self, pack: dict):
        seen = set()
        for snapshot in Snapshot.objects.filter(source__startswith="lfr_", encoding="xlsx"):
            if snapshot.source not in seen:
                seen.add(snapshot.source)
                if snapshot.source.split("_", 2)[2] in pack["returns"]:
                    yield snapshot

    def forms(self):
        """The newest version of each year's blank form."""
        seen = set()
        for snapshot in Snapshot.objects.filter(source__endswith="_form", encoding="xlsx"):
            if snapshot.source.startswith("lfr_") and snapshot.source not in seen:
                seen.add(snapshot.source)
                yield snapshot

    def test_names(self, draft, base: dict) -> list[str]:
        """Read every workbook with the finished rules, as an install would, and rebuild the
        LGBF's costs with them and with the published rules."""
        try:
            packs.validate(draft.content)
        except packs.PackError as error:
            return [f"The draft isn't a valid pack: {watch.plain(str(error), 200)}"]
        problems, trial = [], cost_checks.Trial(draft.content)
        for source, reading in lfr_rules.saved(draft.content):
            trial.add(source, reading)
            _, year, code = source.split("_", 2)
            found = reading.problems + lfr_rules.check(reading, draft.content, code, year)
            if found:
                more = f" (and {len(found) - 1} more)" if len(found) > 1 else ""
                problems.append(f"{source}: {watch.plain(found[0], 250)}{more}")
        before = cost_checks.Trial(base)
        for source, reading in lfr_rules.saved(base):
            before.add(source, reading)
        return problems + trial.problems(before)

    def hold(self, name: str, draft, by_itself: bool = False) -> None:
        """Keep the draft for the person who runs this collector, or do what they asked."""
        state, sign = RuleDraft.State, propose.signature(draft)
        row = RuleDraft.objects.filter(family=name).first() or RuleDraft(family=name)
        label, before = f"{name.upper()} rules no. {draft.content['number']}", row.state
        if by_itself and row.signature != sign:
            before = state.ASKED
        if before == state.HANDED or (before == state.ASKED and draft.ready):
            done = propose.offer(self.github, draft, self.memory.setdefault("proposals", {}))
            self.stdout.write(f"Pull request: {done.state} {done.url}")
            row.state, row.url = state.OFFERED, done.url if done.url.startswith("https://") else ""
            if draft.ready:
                self.tell(f"{label} are ready", "Merge the pull request on GitHub to publish them.")
            else:
                self.tell(f"{label} need Claude", "Ask Claude to finish the pull request.")
        elif before == state.ASKED:
            row.state = state.FAILED
            self.tell(f"{label} need another look", "See To settle, from the app's Data page.")
        elif not row.pk or before == state.CHANGED or row.signature != sign:
            row.state = state.WAITING
            if before != state.CHANGED:
                self.tell(f"{label} wait for you", "See To settle, from the app's Data page.")
        row.number, row.signature = draft.content["number"], sign
        row.findings = [dataclasses.asdict(finding) for finding in draft.findings]
        row.problems, row.questions = draft.problems, list(draft.questions.values())
        row.save()

    def save_public(self, name: str) -> bool:
        """Keep every version of one of the other sources' files."""
        check = public.ingest(name)
        if check.outcome == check.Outcome.FAILED:
            self.unreachable(name, "files")
            self.stdout.write(f"{name}: {check.detail}")
            return False
        self.reached(name, "files")
        self.stdout.write(f"{name}: {check.detail or 'no new files'}")
        return True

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
            else:
                logger.info("%s: still can't share; told already, so not again", name)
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
        with transaction.atomic():  # the web process reads these too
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
        logger.warning("%s: couldn't check %s, failing since %s (the reason is above)",
                       name, key, entry["since"][:16])  # fmt: skip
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
