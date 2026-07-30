"""
GitHub App authentication.

A GitHub App authenticates in two steps:
  1. Sign a short-lived JWT with the App's private key (RS256) — this
     proves "I am App #123".
  2. Exchange that JWT for an installation access token scoped to one
     specific installation — this proves "...and I'm acting on behalf of
     this specific org's installation, with only the permissions they
     granted".

Both steps are real, runnable code here. What can't be tested without a
live GitHub App registration is step 2 actually succeeding — GitHub will
correctly reject a JWT signed with a private key it doesn't recognize.
Step 1 (the signing itself) and the request shape are verified in tests
against a locally generated throwaway keypair; see
tests/test_github_app_auth.py.
"""

import time

import httpx
from jose import jwt

from app.config import get_settings

GITHUB_API_BASE = "https://api.github.com"


class GitHubAppConfigError(Exception):
    """Raised when GITHUB_APP_ID / GITHUB_APP_PRIVATE_KEY aren't set."""


def build_app_jwt(app_id: str, private_key_pem: str, expire_seconds: int = 540) -> str:
    """Builds the App-level JWT per GitHub's documented scheme: `iat`
    backdated by 60s to tolerate clock drift, `exp` at most 10 minutes out
    (GitHub rejects longer), `iss` is the numeric App ID.
    """
    now = int(time.time())
    payload = {"iat": now - 60, "exp": now + expire_seconds, "iss": app_id}
    return jwt.encode(payload, private_key_pem, algorithm="RS256")


async def get_installation_token(installation_id: int) -> dict:
    """Exchanges the App JWT for a short-lived (~1hr) installation access
    token scoped to `installation_id`. Requires GITHUB_APP_ID and
    GITHUB_APP_PRIVATE_KEY to be configured with a real, registered
    GitHub App — raises GitHubAppConfigError if they aren't, rather than
    silently falling back to unauthenticated requests.
    """
    settings = get_settings()
    if not settings.github_app_id or not settings.github_app_private_key:
        raise GitHubAppConfigError(
            "GITHUB_APP_ID and GITHUB_APP_PRIVATE_KEY must be set to obtain an installation token"
        )

    app_jwt = build_app_jwt(settings.github_app_id, settings.github_app_private_key)
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(
            f"{GITHUB_API_BASE}/app/installations/{installation_id}/access_tokens",
            headers={
                "Authorization": f"Bearer {app_jwt}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        response.raise_for_status()
        return response.json()  # {"token": "...", "expires_at": "...", "permissions": {...}}
