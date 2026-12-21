"""A small client for GitHub's API, for the collector's pull requests (propose.py).

It holds a token that can write to the repo, so it talks to one repo on api.github.com only,
follows no redirects, and never puts the token in an error or a log.
"""

import base64
import json
import re
import urllib.error
import urllib.request

API = "https://api.github.com"
MAX_BYTES = 5 * 1024 * 1024


class GitHubError(Exception):
    def __init__(self, status: int, what: str):
        super().__init__(f"GitHub answered {status} to {what}")
        self.status = status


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
        request = urllib.request.Request(  # noqa: S310 (always https://api.github.com)
            address,
            data=json.dumps(data).encode() if data is not None else None,
            method=method,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": "benchmarkingapp-collector",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        if self.token:
            request.add_unredirected_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.build_opener(NoRedirects).open(request, timeout=60) as response:
                answer = json.loads(response.read(MAX_BYTES) or "null")
        except urllib.error.HTTPError as error:
            raise GitHubError(error.code, f"{method} {path}") from None
        if path == "/graphql" and answer.get("errors"):
            raise GitHubError(200, "a GraphQL change")
        return answer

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
