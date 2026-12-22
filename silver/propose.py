"""Offer a drafted rule pack as a pull request. Used only by the collector (`watch_sources`).

It may push only to `pack/<source>-<number>`, and never forces a push, merges, tags or
publishes: merging is the user's decision. A draft that needs a person is opened as a *draft*
pull request, which GitHub won't merge until it's marked as ready.
"""

import json
import re
from dataclasses import dataclass

from .github import GitHub
from .packs import digest
from .watch import Draft

BRANCH = re.compile(r"^pack/[a-z]+-\d+$")
# Never the token owner's own address, because the repo is public.
AUTHOR = {"name": "Source watcher", "email": "41050368+Gubbinz117@users.noreply.github.com"}


@dataclass
class Outcome:
    state: str  # "same", "opened", "updated" or "left alone"
    url: str = ""


def signature(draft: Draft) -> str:
    """The same for the same draft on another day, so it's offered once."""
    content = {k: v for k, v in draft.content.items() if k not in ("made", "why")}
    parts = [content, [f.what for f in draft.findings], bool(draft.problems)]
    return digest(json.dumps(parts, sort_keys=True).encode())


def commit(github: GitHub, draft: Draft, parent: str) -> str:
    """Make a commit holding the pack on top of `parent`. No branch moves yet."""
    source, number = draft.content["source"], draft.content["number"]
    text = json.dumps(draft.content, indent=1, ensure_ascii=False) + "\n"
    base = github.call("GET", f"git/commits/{parent}")["tree"]["sha"]
    entry = {"path": f"packs/{source}/{number}.json", "mode": "100644", "type": "blob"}
    tree = github.call(
        "POST", "git/trees", {"base_tree": base, "tree": [entry | {"content": text}]}
    )
    message = f"Draft {source.upper()} rules no. {number}\n\n{draft.content['why']}\n"
    made = {"message": message, "tree": tree["sha"], "parents": [parent], "author": AUTHOR}
    return github.call("POST", "git/commits", made | {"committer": AUTHOR})["sha"]


def title(draft: Draft) -> str:
    name = f"{draft.content['source'].upper()} rules no. {draft.content['number']}"
    return name if draft.ready else f"{name} (needs Claude)"


def describe(draft: Draft) -> str:
    """The pull request's text. Names from the files are already cleaned (watch.plain)."""
    from bronze.sources import SOURCES

    titles = {source.key: source.title for source in SOURCES}
    if draft.content["source"] == "lfr":
        returns = draft.content["returns"].items()
        titles = {code: f"Council spending, {spec['title']}" for code, spec in returns}
    elif "tables" in draft.content:
        from bronze.public import SOURCES as PUBLIC

        titles = dict.fromkeys(draft.content["tables"], PUBLIC[draft.content["source"]])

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
            "It read every version the collector has saved with these rules. "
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


def offer(github: GitHub, draft: Draft, memory: dict) -> Outcome:
    """Push the draft and open or update its pull request. `memory` is kept between runs."""
    name = f"{draft.content['source']}-{draft.content['number']}"
    branch, sign = f"pack/{name}", signature(draft)
    if not BRANCH.match(branch):
        raise ValueError(f"Not a branch the watcher may push: {branch}")
    before = memory.get(name, {})
    if before.get("signature") == sign and before.get("url"):
        return Outcome("same", before["url"])  # still open, or closed because it wasn't wanted
    remote = github.branch(branch)
    if remote and remote != before.get("sha"):
        # Someone has worked on it since. Never overwrite that.
        memory[name] = before | {"signature": sign, "url": before.get("url") or "unknown"}
        return Outcome("left alone", before.get("url", ""))
    if not remote or before.get("signature") != sign:
        sha = commit(github, draft, remote or github.branch("main"))
        if remote:
            github.call("PATCH", f"git/refs/heads/{branch}", {"sha": sha, "force": False})
        else:
            github.call("POST", "git/refs", {"ref": f"refs/heads/{branch}", "sha": sha})
        # Without a url yet, so a failure from here on is tried again next time.
        memory[name] = {"signature": sign, "sha": sha, "url": ""}
    owner = github.repo.split("/")[0]
    text = {"title": title(draft), "body": describe(draft)}
    found = github.call("GET", f"pulls?state=open&head={owner}:{branch}")
    if found:
        state, pull = "updated", github.call("PATCH", f"pulls/{found[0]['number']}", text)
        if found[0]["draft"] == draft.ready:
            change = "markPullRequestReadyForReview" if draft.ready else "convertPullRequestToDraft"
            query = (
                f"mutation($id: ID!) {{ {change}(input: {{pullRequestId: $id}}) "
                "{ clientMutationId } }"
            )
            variables = {"id": found[0]["node_id"]}
            github.call("POST", "/graphql", {"query": query, "variables": variables})
    else:
        opened = text | {"head": branch, "base": "main", "draft": not draft.ready}
        state, pull = "opened", github.call("POST", "pulls", opened)
    memory[name]["url"] = pull["html_url"]
    return Outcome(state, pull["html_url"])
