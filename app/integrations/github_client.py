"""
Minimal GitHub REST API client — just the endpoints the ingestion pipeline
needs, not a general-purpose SDK. Works two ways:

  - `GitHubClient(token=installation_token)` — authenticated as an
    installation, for private repos and higher rate limits.
  - `GitHubClient()` — unauthenticated, works fine for public repos at
    GitHub's standard 60 requests/hour anonymous rate limit. This is what
    lets the ingestion pipeline be tested against a real public repo
    without needing a registered GitHub App.
"""

from __future__ import annotations

import base64
import time

import httpx

from app.integrations.github_app_auth import GITHUB_API_BASE


class GitHubAPIError(Exception):
    """Carries enough information for the caller to decide whether this is
    worth retrying, instead of forcing every caller to re-derive it from a
    raw status code. `retryable` covers rate limits (primary: 403/429 with
    a zeroed X-RateLimit-Remaining or Retry-After header; secondary: an
    explicit Retry-After) and transient 5xx responses. A 403 WITHOUT a
    rate-limit signal is a real permission problem — not retryable, and
    retrying it would just hammer a repo we're not allowed to read.
    404/401/422 are never retryable: the repo doesn't exist, the token is
    bad, or the request itself is malformed — waiting won't fix any of
    those.
    """

    def __init__(self, status_code: int, message: str, retry_after_seconds: int | None = None):
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds
        self.retryable = retry_after_seconds is not None or status_code in {429, 500, 502, 503, 504}
        super().__init__(f"GitHub API error {status_code}: {message}")


def _classify_error(response: httpx.Response) -> GitHubAPIError:
    status = response.status_code
    retry_after_header = response.headers.get("retry-after")
    if retry_after_header is not None:
        try:
            return GitHubAPIError(status, response.text[:300], retry_after_seconds=int(retry_after_header))
        except ValueError:
            pass

    if status in (403, 429) and response.headers.get("x-ratelimit-remaining") == "0":
        reset_header = response.headers.get("x-ratelimit-reset")
        retry_after = None
        if reset_header:
            try:
                retry_after = max(1, int(reset_header) - int(time.time()))
            except ValueError:
                retry_after = None
        return GitHubAPIError(status, response.text[:300], retry_after_seconds=retry_after or 60)

    return GitHubAPIError(status, response.text[:300])


class GitHubClient:
    def __init__(self, token: str | None = None):
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._headers = headers

    async def _get(self, path: str, params: dict | None = None) -> httpx.Response:
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                response = await client.get(
                    f"{GITHUB_API_BASE}{path}", headers=self._headers, params=params
                )
        except (httpx.TimeoutException, httpx.ConnectError, httpx.ReadError) as exc:
            # Transport-level failure (network blip, DNS hiccup) — no HTTP
            # response to classify, but this is exactly the kind of thing
            # that's usually gone on the next attempt.
            raise GitHubAPIError(0, f"transport error: {exc}", retry_after_seconds=30) from exc

        if response.status_code >= 400:
            raise _classify_error(response)
        return response

    async def list_installation_repos(self) -> list[dict]:
        """GET /installation/repositories — only valid with an
        installation token, not unauthenticated."""
        response = await self._get("/installation/repositories")
        return response.json().get("repositories", [])

    async def get_default_branch(self, owner: str, repo: str) -> str:
        response = await self._get(f"/repos/{owner}/{repo}")
        return response.json()["default_branch"]

    async def get_repo_tree(self, owner: str, repo: str, ref: str) -> list[dict]:
        """Full recursive file tree at `ref`. GitHub truncates the response
        past ~100k entries (`truncated: true`) — fine for the file-count
        ceiling the scanner already applies, worth revisiting if this ever
        points at a monorepo of that size."""
        response = await self._get(
            f"/repos/{owner}/{repo}/git/trees/{ref}", params={"recursive": "1"}
        )
        return response.json().get("tree", [])

    async def get_file_content(self, owner: str, repo: str, path: str, ref: str) -> str:
        response = await self._get(f"/repos/{owner}/{repo}/contents/{path}", params={"ref": ref})
        data = response.json()
        if data.get("encoding") != "base64":
            raise GitHubAPIError(500, f"Unexpected encoding for {path}: {data.get('encoding')}")
        return base64.b64decode(data["content"]).decode("utf-8", errors="replace")
