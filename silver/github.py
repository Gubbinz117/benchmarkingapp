"""A small client for GitHub's API, for the collector's pull requests (propose.py) and history
(share.py).

It holds a token that can write to the repo, so it talks to one repo on api.github.com only,
follows no redirects, and never puts the token in an error or a log.
"""

import base64
import json
import logging
import re
import time
import urllib.error
import urllib.request

from bronze.history import FILE, INDEX

logger = logging.getLogger(__name__)

API = "https://api.github.com"
UPLOADS = "https://uploads.github.com"
FAMILY = re.compile(r"^[a-z]+$")
MAX_BYTES = 5 * 1024 * 1024
ATTEMPTS, WAIT = 3, 20  # seconds, more each time
FAULTS = (502, 503, 504)


class GitHubError(Exception):
    def __init__(self, status: int, what: str, said: str = ""):
        answer = f"answered {status}" if status else "gave no answer"
        super().__init__(f"GitHub {answer} to {what}" + (f": {said}" if said else ""))
        self.status = status


def github_said(error) -> str:
    """GitHub's own words about an error (its JSON "message" and "errors"), for the log.
    They never hold the token."""
    try:
        found = json.loads(error.read(4000) or b"{}")
    except ValueError, OSError:
        return ""
    if not isinstance(found, dict):
        return ""
    words = str(found.get("message", ""))
    if errors := found.get("errors"):
        words += f" {json.dumps(errors)[:300]}"
    return words[:500]


class NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class GitHub:
    def __init__(self, repo: str, token: str = ""):
        if not re.match(r"^[\w.-]+/[\w.-]+$", repo):
            raise ValueError("Not a repo")
        self.repo, self.token = repo, token

    def call(self, method: str, path: str, data: dict | None = None):
        """`path` is within the repo, or "/graphql"."""
        address = f"{API}/graphql" if path == "/graphql" else f"{API}/repos/{self.repo}/{path}"
        body = json.dumps(data).encode() if data is not None else None
        answer = json.loads(self.send(method, address, path, body) or "null")
        if path == "/graphql" and answer.get("errors"):
            raise GitHubError(200, "a GraphQL change")
        return answer

    def send(self, method: str, address: str, what: str, body: bytes | None, kind: str = "json"):
        request = urllib.request.Request(  # noqa: S310 (always https, to GitHub)
            address,
            data=body,
            method=method,
            headers={
                "Accept": "application/vnd.github+json",
                "Content-Type": f"application/{kind}",
                "User-Agent": "benchmarkingapp-collector",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        if self.token:
            request.add_unredirected_header("Authorization", f"Bearer {self.token}")
        for attempt in range(1, ATTEMPTS + 1):
            try:
                opener = urllib.request.build_opener(NoRedirects)
                with opener.open(request, timeout=60) as response:
                    return response.read(MAX_BYTES)
            except urllib.error.HTTPError as error:
                # GitHub's own passing faults (502, 503, 504): reads are tried again soon.
                # A failed upload may leave a half file, so `share.upload` handles those.
                said = github_said(error)
                if method != "GET" or error.code not in FAULTS or attempt == ATTEMPTS:
                    raise GitHubError(error.code, f"{method} {what}", said) from None
                logger.warning("GitHub answered %s to %s %s, try %s: %s", error.code, method,
                               what, attempt, said)  # fmt: skip
            except (urllib.error.URLError, TimeoutError) as error:
                reason = getattr(error, "reason", error)
                if method != "GET" or attempt == ATTEMPTS:
                    raise GitHubError(0, f"{method} {what}", f"no answer: {reason}") from None
                logger.warning("GitHub didn't answer %s %s, try %s: %s", method, what, attempt,
                               reason)  # fmt: skip
            time.sleep(WAIT * attempt)

    # The shared history. Only these make or change a release, and only one tagged
    # `history-<family>`: never the app's own, and never "latest".

    def history(self, family: str) -> dict | None:
        """The family's release, or None if there isn't one."""
        try:
            return self.call("GET", f"releases/tags/{self.history_tag(family)}")
        except GitHubError as error:
            if error.status == 404:
                return None
            raise

    def start_history(self, family: str, title: str, about: str) -> dict:
        return self.call(
            "POST",
            "releases",
            {
                "tag_name": self.history_tag(family),
                "target_commitish": "main",
                "name": title,
                "body": about,
                "make_latest": "false",
            },
        )

    def history_tag(self, family: str) -> str:
        if not FAMILY.match(family):
            raise ValueError("Not a family of files")
        return f"history-{family}"

    def its_own(self, release: dict) -> int:
        if not re.match(r"^history-[a-z]+$", release["tag_name"]):
            raise ValueError("Not a shared history")
        return int(release["id"])

    def assets(self, release: dict) -> dict[str, dict]:
        """The release's files, by name."""
        found, page = {}, 1
        while True:
            path = f"releases/{self.its_own(release)}/assets?per_page=100&page={page}"
            listed = self.call("GET", path)
            found |= {item["name"]: item for item in listed}
            if len(listed) < 100:
                return found
            page += 1

    def asset(self, asset: dict, limit: int) -> bytes:
        """A public file's content. No token: it's sent on to another address."""
        from .packs import github

        return github(asset["browser_download_url"], limit)

    def upload(self, release: dict, name: str, content: bytes) -> None:
        if not re.match(r"^[\w.-]+$", name):
            raise ValueError("Not a file name")
        path = f"releases/{self.its_own(release)}/assets?name={name}"
        address = f"{UPLOADS}/repos/{self.repo}/{path}"
        self.send("POST", address, path, content, "octet-stream")

    def remove_asset(self, asset: dict) -> None:
        if not (INDEX.match(asset["name"]) or FILE.match(asset["name"])):
            raise ValueError("Not a file of a shared history")
        self.call("DELETE", f"releases/assets/{int(asset['id'])}")

    def branch(self, name: str) -> str:
        """The commit a branch is at, or "" if it doesn't exist."""
        try:
            return self.call("GET", f"git/ref/heads/{name}")["object"]["sha"]
        except GitHubError as error:
            if error.status == 404:
                return ""
            raise

    def newest_pack(self, source: str) -> int:
        """The highest pack number on main, or 0."""
        listed = self.call("GET", f"contents/packs/{source}?ref=main")
        numbers = [re.match(r"^(\d+)\.json$", item["name"]) for item in listed]
        return max((int(number[1]) for number in numbers if number), default=0)

    def pack(self, source: str, number: int) -> bytes:
        found = self.call("GET", f"contents/packs/{source}/{number}.json?ref=main")
        return base64.b64decode(found["content"])
