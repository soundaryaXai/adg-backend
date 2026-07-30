"""
GitHub App integration helpers.

Two things live here that don't need a live GitHub App to be correct:
building the install URL, and verifying a webhook's HMAC signature. The
parts that DO need live credentials — exchanging an installation for a
short-lived token, calling the GitHub API — are deliberately left for the
ingestion-service build step, since that's where they'll actually be used
and can be tested against a real (or recorded) GitHub response.
"""

import hashlib
import hmac

from app.config import get_settings

settings = get_settings()


def build_install_url() -> str:
    """URL that starts the GitHub App installation flow. GitHub redirects
    back to our configured callback with `installation_id` and `setup_action`
    once the org's admin approves the install."""
    if not settings.github_app_id:
        raise ValueError("GITHUB_APP_ID is not configured")
    return f"https://github.com/apps/{settings.github_app_id}/installations/new"


def verify_webhook_signature(payload_body: bytes, signature_header: str | None) -> bool:
    """Verifies the `X-Hub-Signature-256` header GitHub sends on every
    webhook delivery, per GitHub's documented HMAC-SHA256 scheme. Rejects
    (returns False) if the secret isn't configured, the header is missing,
    or the digest doesn't match — never fails open.
    """
    if not settings.github_webhook_secret or not signature_header:
        return False
    if not signature_header.startswith("sha256="):
        return False

    expected = hmac.new(
        key=settings.github_webhook_secret.encode("utf-8"),
        msg=payload_body,
        digestmod=hashlib.sha256,
    ).hexdigest()
    provided = signature_header.removeprefix("sha256=")
    return hmac.compare_digest(expected, provided)
