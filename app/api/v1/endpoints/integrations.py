"""
GitHub App integration endpoints.

`install-url` and `callback` complete the "connect your GitHub org" flow
up to the point where we know which of our orgs an installation belongs
to. Turning that into actual `Repository` rows requires calling the
GitHub API with the installation's token to list repos — that call
belongs in the ingestion service (next build step), not here, since this
router shouldn't need live GitHub credentials to be correct and testable.

`webhook` is real and fully functional today: signature verification and
event-type routing don't depend on anything external.
"""

import logging
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_org
from app.core.github import build_install_url, verify_webhook_signature
from app.core.security import create_state_token, decode_state_token
from app.database import get_db
from app.integrations.github_app_auth import GitHubAppConfigError, get_installation_token
from app.integrations.ingestion import scan_repo_into_service
from app.models.organization import Organization
from app.models.repository import Repository
from app.models.service import Service
from app.schemas.service import ScanRepoRequest
from app.worker import scan_repo_task

router = APIRouter(prefix="/integrations/github", tags=["integrations"])
logger = logging.getLogger("adg.integrations.github")

STATE_PURPOSE = "github_install"


@router.get("/install-url")
async def get_install_url(org: Organization = Depends(get_current_org)) -> dict[str, str]:
    """Returns the URL to send the user to in order to install the GitHub
    App, with a signed state token identifying which org the resulting
    installation belongs to."""
    state = create_state_token(org.id, purpose=STATE_PURPOSE)
    url = f"{build_install_url()}?state={state}"
    return {"install_url": url, "state": state}


@router.get("/callback")
async def install_callback(
    installation_id: int,
    state: str,
    setup_action: str | None = None,
) -> dict[str, str | int]:
    """GitHub redirects the browser here after the user approves (or
    cancels) the install. We only need to confirm the state token and
    acknowledge — enumerating the installed repos and creating `Repository`
    rows happens in the ingestion service, which calls the GitHub API with
    a real installation token to do it properly rather than guessing.
    """
    try:
        org_id = decode_state_token(state, expected_purpose=STATE_PURPOSE)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    logger.info(
        "github_install_callback org_id=%s installation_id=%s setup_action=%s",
        org_id, installation_id, setup_action,
    )
    return {
        "organization_id": str(org_id),
        "installation_id": installation_id,
        "setup_action": setup_action or "install",
        "status": "received",
    }


@router.post("/webhook", status_code=status.HTTP_202_ACCEPTED)
async def github_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
    x_hub_signature_256: str | None = Header(default=None),
    x_github_event: str | None = Header(default=None),
) -> dict:
    """Receives GitHub App webhook deliveries. Every delivery's HMAC
    signature is verified against GITHUB_WEBHOOK_SECRET before the payload
    is trusted at all — an unverifiable delivery is rejected outright, not
    processed defensively.
    """
    body = await request.body()
    if not verify_webhook_signature(body, x_hub_signature_256):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid webhook signature")

    payload = await request.json()

    if x_github_event == "ping":
        return {"status": "pong"}

    if x_github_event == "installation":
        action = payload.get("action")
        account = payload.get("installation", {}).get("account", {}).get("login")
        logger.info("github_webhook installation action=%s account=%s", action, account)
        # TODO(repo-auto-discovery): on action == "created", call
        # list_installation_repos() and create Repository rows. On
        # "deleted", deactivate the matching rows.
        return {"status": "accepted", "event": "installation", "action": action or "unknown"}

    if x_github_event == "push":
        repo_full_name = payload.get("repository", {}).get("full_name")
        commit_sha = payload.get("after")
        ref = payload.get("ref", "")
        branch = ref.removeprefix("refs/heads/") if ref.startswith("refs/heads/") else None
        logger.info("github_webhook push repo=%s commit=%s", repo_full_name, commit_sha)

        if not repo_full_name:
            return {"status": "accepted", "event": "push", "scans_queued": 0}

        repo_result = await db.execute(
            select(Repository).where(Repository.full_name == repo_full_name)
        )
        repository = repo_result.scalar_one_or_none()
        if not repository:
            # No repo connected under this full_name yet — nothing to scan.
            return {"status": "accepted", "event": "push", "scans_queued": 0}

        services_result = await db.execute(
            select(Service).where(Service.repository_id == repository.id)
        )
        services = list(services_result.scalars().all())

        owner, _, repo_name = repo_full_name.partition("/")
        queued = []
        for service in services:
            scan_repo_task.delay(str(service.id), owner, repo_name, branch)
            queued.append(str(service.id))

        return {"status": "accepted", "event": "push", "scans_queued": len(queued), "service_ids": queued}

    return {"status": "accepted", "event": x_github_event or "unknown"}


@router.post("/scan-repo/{service_id}")
async def scan_repo(
    service_id: uuid.UUID,
    payload: ScanRepoRequest,
    org: Organization = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Runs the ingestion pipeline against a real repo for one service:
    fetches source files from GitHub, scans them for dependency patterns,
    writes the result as the service's live_topology, and runs drift
    detection against whatever's already declared.

    Uses an installation token if the service's repository has one on
    file; otherwise falls back to unauthenticated GitHub API access, which
    works for public repos at GitHub's standard rate limit.
    """
    result = await db.execute(
        select(Service)
        .options(selectinload(Service.repository))
        .where(Service.id == service_id, Service.organization_id == org.id)
    )
    service = result.scalar_one_or_none()
    if not service:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Service not found")

    github_token = None
    if service.repository and service.repository.install_ref:
        try:
            token_response = await get_installation_token(int(service.repository.install_ref))
            github_token = token_response["token"]
        except GitHubAppConfigError as exc:
            raise HTTPException(
                status.HTTP_412_PRECONDITION_FAILED,
                f"Repository has an installation on file but the app isn't configured: {exc}",
            ) from exc

    try:
        return await scan_repo_into_service(
            db=db,
            service=service,
            owner=payload.owner,
            repo=payload.repo,
            ref=payload.ref,
            max_files=payload.max_files,
            github_token=github_token,
        )
    except Exception as exc:  # noqa: BLE001 — surface GitHub/network failures as a clean 502
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"GitHub ingestion failed: {exc}") from exc
