"""Offer a drafted rule pack as a pull request. Used only by `watch_sources` in the dev environment.

It may push only to `pack/<source>-<number>`, and never forces a push, merges, tags or
publishes: merging is the user's decision. A draft that needs a person is opened as a *draft*
pull request, which GitHub won't merge until it's marked as ready.
"""

import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .packs import digest
from .watch import Draft

BRANCH = re.compile(r"^pack/[a-z]+-\d+$")
MAIN = "refs/remotes/origin/main"


@dataclass
class Outcome:
    state: str  # "same", "opened", "updated" or "left alone"
    url: str = ""


def signature(draft: Draft) -> str:
    """The same for the same draft on another day, so it's offered once."""
    content = {k: v for k, v in draft.content.items() if k not in ("made", "why")}
    parts = [content, [f.what for f in draft.findings], bool(draft.problems)]
    return digest(json.dumps(parts, sort_keys=True).encode())


def run(repo: Path, *command: str, stdin: str | None = None, **env: str) -> str:
    done = subprocess.run(  # noqa: S603 (a list, never a shell)
        command, cwd=repo, input=stdin, capture_output=True, text=True, timeout=120,
        env=os.environ | {"GIT_TERMINAL_PROMPT": "0"} | env,
    )  # fmt: skip
    if done.returncode:
        raise RuntimeError(f"{' '.join(command[:3])} failed: {done.stderr.strip()[-300:]}")
    return done.stdout.strip()


def commit(repo: Path, draft: Draft, parent: str) -> str:
    """Commit the pack on top of `parent` without touching the checked-out files."""
    source, number = draft.content["source"], draft.content["number"]
    text = json.dumps(draft.content, indent=1, ensure_ascii=False) + "\n"
    blob = run(repo, "git", "hash-object", "-w", "--stdin", stdin=text)
    with tempfile.TemporaryDirectory() as folder:
        index = {"GIT_INDEX_FILE": str(Path(folder) / "index")}
        run(repo, "git", "read-tree", parent, **index)
        entry = f"100644,{blob},packs/{source}/{number}.json"
        run(repo, "git", "update-index", "--add", "--cacheinfo", entry, **index)
        tree = run(repo, "git", "write-tree", **index)
    message = f"Draft {source.upper()} rules no. {number}\n\n{draft.content['why']}\n"
    return run(repo, "git", "commit-tree", tree, "-p", parent, stdin=message)


def title(draft: Draft) -> str:
    name = f"{draft.content['source'].upper()} rules no. {draft.content['number']}"
    return name if draft.ready else f"{name} (needs Claude)"


def describe(draft: Draft) -> str:
    """The pull request's text. Names from the files are already cleaned (watch.plain)."""
    from bronze.sources import SOURCES

    titles = {source.key: source.title for source in SOURCES}

    def lines(findings):
        return [
            f"- **{titles.get(f.source, f.source)}**: {f.what}. {f.evidence}".rstrip()
            for f in findings
        ]

    proved = [f for f in draft.findings if f.proved]
    open_ = [f for f in draft.findings if not f.proved]
    text = ["The daily watcher found that a published file changed."]
    if draft.ready:
        text += [
            "It read every version saved in the dev environment with these rules. "
            "**Merging publishes them**, and installs pick them up within a day.",
        ]
    else:
        text += ['**Don\'t merge this yet.** Ask Claude: "Finish the rules in this pull request."']
    for heading, found in (("Settled", lines(proved)), ("Not settled", lines(open_))):
        if found:
            text += [f"### {heading}", "\n".join(found)]
    if draft.problems:
        text += ["### Failed tests", "\n".join(f"- {problem}" for problem in draft.problems)]
    return "\n\n".join(text)[:60000]


def offer(repo: Path, draft: Draft, memory: dict) -> Outcome:
    """Push the draft and open or update its pull request. `memory` is kept between runs."""
    name = f"{draft.content['source']}-{draft.content['number']}"
    branch, sign = f"pack/{name}", signature(draft)
    if not BRANCH.match(branch):
        raise ValueError(f"Not a branch the watcher may push: {branch}")
    before = memory.get(name, {})
    if before.get("signature") == sign and before.get("url"):
        return Outcome("same", before["url"])  # still open, or closed because it wasn't wanted
    listed = run(repo, "git", "ls-remote", "origin", f"refs/heads/{branch}")
    remote = listed.split()[0] if listed else ""
    if remote and remote != before.get("sha"):
        # Someone has worked on it since. Never overwrite that.
        memory[name] = before | {"signature": sign, "url": before.get("url") or "unknown"}
        return Outcome("left alone", before.get("url", ""))
    if not remote or before.get("signature") != sign:
        if remote:
            run(repo, "git", "fetch", "--quiet", "origin", f"refs/heads/{branch}")
        sha = commit(repo, draft, remote or run(repo, "git", "rev-parse", MAIN))
        run(repo, "git", "push", "--quiet", "origin", f"{sha}:refs/heads/{branch}")
        # Without a url yet, so a failure from here on is tried again next time.
        memory[name] = {"signature": sign, "sha": sha, "url": ""}
    found = json.loads(
        run(repo, "gh", "pr", "list", "--head", branch, "--state", "open", "--json", "url,isDraft")
    )
    body = describe(draft)
    if found:
        url, state = found[0]["url"], "updated"
        run(repo, "gh", "pr", "edit", url, "--title", title(draft), "--body-file", "-", stdin=body)
        if found[0]["isDraft"] == draft.ready:
            run(repo, "gh", "pr", "ready", url, *([] if draft.ready else ["--undo"]))
    else:
        flags = [] if draft.ready else ["--draft"]
        url = run(
            repo, "gh", "pr", "create", "--base", "main", "--head", branch,
            "--title", title(draft), "--body-file", "-", *flags, stdin=body,
        ).splitlines()[-1]  # fmt: skip
        state = "opened"
    memory[name]["url"] = url
    return Outcome(state, url)
