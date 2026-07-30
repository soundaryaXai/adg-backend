"""
Celery application instance and tasks.

Repo-scan tasks land here so webhook handlers can enqueue work instead of
running the ingestion pipeline inline on the request thread — a push to a
large repo shouldn't hold GitHub's webhook delivery (which times out
after 10s) hostage to however long static analysis takes.
"""

import asyncio
import logging
import uuid

from celery import Celery

from app.config import get_settings

settings = get_settings()

celery_app = Celery(
    "adg",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
)

logger = logging.getLogger("adg.worker")


@celery_app.task(name="adg.ping")
def ping() -> str:
    """Smoke-test task to confirm the worker is alive and wired up."""
    return "pong"


async def _scan_repo_async(service_id: str, owner: str, repo: str, ref: str | None) -> dict:
    # Imported lazily so Celery worker startup doesn't pay for the full
    # app import graph (DB engine, FastAPI app, etc.) unless a task
    # actually needs it.
    from sqlalchemy import select

    from app.database import AsyncSessionLocal
    from app.integrations.github_app_auth import GitHubAppConfigError, get_installation_token
    from app.integrations.ingestion import scan_repo_into_service
    from app.models.service import Service

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Service).where(Service.id == uuid.UUID(service_id)))
        service = result.scalar_one_or_none()
        if not service:
            logger.warning("scan_repo_task: service %s not found, skipping", service_id)
            return {"status": "skipped", "reason": "service not found"}

        github_token = None
        # NOTE: Repository.install_ref lookup is left for the
        # auto-discovery follow-up — for now this task runs
        # unauthenticated unless a token is passed in explicitly.

        try:
            return await scan_repo_into_service(
                db=db, service=service, owner=owner, repo=repo, ref=ref,
                max_files=40, github_token=github_token,
            )
        except Exception as exc:
            logger.exception("scan_repo_task failed for service %s", service_id)
            return {"status": "error", "error": str(exc)}


@celery_app.task(name="adg.scan_repo", bind=True, max_retries=2, default_retry_delay=30)
def scan_repo_task(self, service_id: str, owner: str, repo: str, ref: str | None = None) -> dict:
    """Async entrypoint's sync wrapper — Celery tasks are plain sync
    functions, so each task run gets its own event loop and its own DB
    session (session-per-task, not shared across the worker process)."""
    try:
        return asyncio.run(_scan_repo_async(service_id, owner, repo, ref))
    except Exception as exc:
        raise self.retry(exc=exc)

