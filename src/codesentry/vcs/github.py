"""Minimal GitHub REST client for pull-request review.

Only three operations are needed, so this uses `httpx` directly rather than
pulling in a full SDK: fetch a PR's diff, list its files, and post/update a
single summary comment.

Security notes:

  * The API host is pinned to `api.github.com`. It is never taken from user
    input, so this cannot be turned into an SSRF primitive the way a
    configurable base URL could.
  * The token is read from the environment only, never from an argument, because
    arguments leak through `ps` output and shell history.
  * Comments are *updated in place* rather than appended. A bot that posts a new
    comment on every push buries the conversation, and reviewers stop reading it.
  * The token is never echoed in an error message; failures report status codes
    and the API's own message, which does not contain the credential.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

import httpx

from codesentry.security.redaction import redact

_API = "https://api.github.com"
_TIMEOUT = httpx.Timeout(connect=10.0, read=60.0, write=30.0, pool=10.0)
_MAX_DIFF_BYTES = 4 * 1024 * 1024
_MAX_COMMENT_CHARS = 60_000  # GitHub's limit is 65536; leave headroom.

#: Marker so we can find and update our own previous comment.
COMMENT_MARKER = "<!-- codesentry:summary -->"

_SLUG = re.compile(r"^[A-Za-z0-9._\-]{1,100}/[A-Za-z0-9._\-]{1,100}$")


class GitHubError(RuntimeError):
    """Raised when the GitHub API cannot be used. Message is user-safe."""


@dataclass(frozen=True)
class PullRequestRef:
    owner: str
    repo: str
    number: int

    @property
    def slug(self) -> str:
        return f"{self.owner}/{self.repo}"

    @classmethod
    def parse(cls, repo_slug: str, number: int) -> PullRequestRef:
        slug = repo_slug.strip()
        if slug.startswith("https://github.com/"):
            slug = slug[len("https://github.com/") :]
        slug = slug.strip("/").removesuffix(".git")
        if not _SLUG.match(slug):
            raise GitHubError(f"Expected owner/repo, got {repo_slug!r}.")
        if number < 1:
            raise GitHubError("Pull-request number must be positive.")
        owner, name = slug.split("/", 1)
        return cls(owner=owner, repo=name, number=number)


def token_from_env() -> str | None:
    """Read a token from the conventional environment variables."""
    for var in ("GITHUB_TOKEN", "GH_TOKEN"):
        value = os.environ.get(var)
        if value and value.strip():
            return value.strip()
    return None


class GitHubClient:
    """Thin wrapper over the handful of endpoints we use."""

    def __init__(self, token: str | None = None) -> None:
        self.token = token or token_from_env()

    def _headers(self, accept: str = "application/vnd.github+json") -> dict[str, str]:
        headers = {
            "Accept": accept,
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "codesentry",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _request(
        self, method: str, path: str, *, accept: str = "application/vnd.github+json", **kwargs: object
    ) -> httpx.Response:
        url = f"{_API}{path}"
        try:
            with httpx.Client(timeout=_TIMEOUT, follow_redirects=False) as client:
                response = client.request(
                    method, url, headers=self._headers(accept), **kwargs  # type: ignore[arg-type]
                )
        except httpx.HTTPError as exc:
            raise GitHubError(f"Could not reach the GitHub API: {type(exc).__name__}") from exc

        if response.status_code == 401:
            raise GitHubError("GitHub rejected the token. Check GITHUB_TOKEN.")
        if response.status_code == 403:
            if response.headers.get("x-ratelimit-remaining") == "0":
                raise GitHubError("GitHub rate limit exhausted. Set GITHUB_TOKEN to raise it.")
            raise GitHubError("GitHub denied the request. The token may lack the needed scope.")
        if response.status_code == 404:
            raise GitHubError("Not found. The repository may be private, or the PR may not exist.")
        if response.status_code >= 400:
            raise GitHubError(f"GitHub API error {response.status_code}.")
        return response

    def pull_request(self, ref: PullRequestRef) -> dict[str, object]:
        """Fetch PR metadata (title, head sha, base ref)."""
        path = f"/repos/{ref.owner}/{ref.repo}/pulls/{ref.number}"
        data = self._request("GET", path).json()
        if not isinstance(data, dict):
            raise GitHubError("Unexpected response shape from GitHub.")
        return data

    def pull_request_diff(self, ref: PullRequestRef) -> str:
        """Fetch the PR as a unified diff."""
        path = f"/repos/{ref.owner}/{ref.repo}/pulls/{ref.number}"
        response = self._request("GET", path, accept="application/vnd.github.v3.diff")
        raw = response.content[:_MAX_DIFF_BYTES]
        return raw.decode("utf-8", errors="replace")

    def upsert_comment(self, ref: PullRequestRef, body: str) -> str:
        """Post the summary comment, replacing our previous one if present.

        Returns the comment's HTML URL.
        """
        if not self.token:
            raise GitHubError("Posting a comment needs GITHUB_TOKEN with pull-requests: write.")

        payload_body = f"{COMMENT_MARKER}\n{redact(body)}"
        if len(payload_body) > _MAX_COMMENT_CHARS:
            payload_body = payload_body[:_MAX_COMMENT_CHARS] + "\n\n_(truncated)_"

        existing = self._find_own_comment(ref)
        if existing is not None:
            path = f"/repos/{ref.owner}/{ref.repo}/issues/comments/{existing}"
            data = self._request("PATCH", path, json={"body": payload_body}).json()
        else:
            path = f"/repos/{ref.owner}/{ref.repo}/issues/{ref.number}/comments"
            data = self._request("POST", path, json={"body": payload_body}).json()
        return str(data.get("html_url", "")) if isinstance(data, dict) else ""

    def _find_own_comment(self, ref: PullRequestRef) -> int | None:
        path = f"/repos/{ref.owner}/{ref.repo}/issues/{ref.number}/comments"
        try:
            data = self._request("GET", path, params={"per_page": 100}).json()
        except GitHubError:
            return None
        if not isinstance(data, list):
            return None
        for comment in reversed(data):
            if not isinstance(comment, dict):
                continue
            body = comment.get("body")
            if isinstance(body, str) and COMMENT_MARKER in body:
                cid = comment.get("id")
                if isinstance(cid, int):
                    return cid
        return None
