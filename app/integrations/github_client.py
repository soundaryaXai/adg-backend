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

import httpx

from app.integrations.github_app_auth import GITHUB_API_BASE


class GitHubAPIError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        super().__init__(f"GitHub API error {status_code}: {message}")


class GitHubClient:
    def __init__(self, token: str | None = None):
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._headers = headers

    async def _get(self, path: str, params: dict | None = None) -> httpx.Response:
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.get(
                f"{GITHUB_API_BASE}{path}", headers=self._headers, params=params
            )
        if response.status_code >= 400:
            raise GitHubAPIError(response.status_code, response.text[:300])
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
