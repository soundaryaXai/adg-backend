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


class ServiceNotFoundError(Exception):
    """Raised when the task's service_id doesn't resolve to a row —
    distinct from a GitHub error so it's never mistaken for something
    worth retrying (the service was deleted; waiting won't bring it back)."""


async def _scan_repo_async(service_id: str, owner: str, repo: str, ref: str | None) -> dict:
    # Imported lazily so Celery worker startup doesn't pay for the full
    # app import graph (DB engine, FastAPI app, etc.) unless a task
    # actually needs it.
    from sqlalchemy import select

    from app.database import AsyncSessionLocal
    from app.integrations.ingestion import scan_repo_into_service
    from app.models.service import Service

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Service).where(Service.id == uuid.UUID(service_id)))
        service = result.scalar_one_or_none()
        if not service:
            raise ServiceNotFoundError(service_id)

        # NOTE: Repository.install_ref lookup is left for the
        # auto-discovery follow-up — for now this task runs
        # unauthenticated unless a token is passed in explicitly.
        return await scan_repo_into_service(
            db=db, service=service, owner=owner, repo=repo, ref=ref,
            max_files=40, github_token=None,
        )


@celery_app.task(name="adg.scan_repo", bind=True, max_retries=5, default_retry_delay=60)
def scan_repo_task(self, service_id: str, owner: str, repo: str, ref: str | None = None) -> dict:
    """Async entrypoint's sync wrapper — Celery tasks are plain sync
    functions, so each task run gets its own event loop and its own DB
    session (session-per-task, not shared across the worker process).

    Retryable GitHub errors (rate limits, transient 5xx) go through
    Celery's retry mechanism with a countdown derived from GitHub's own
    Retry-After / X-RateLimit-Reset when available. Everything else —
    a bad repo config, a deleted service, an unexpected bug — is caught
    and returned as a clean error result instead of retrying something
    that will never succeed.
    """
    from app.integrations.github_client import GitHubAPIError

    try:
        return asyncio.run(_scan_repo_async(service_id, owner, repo, ref))
    except GitHubAPIError as exc:
        if exc.retryable:
            logger.warning(
                "scan_repo_task retrying service=%s in %ss (github %s)",
                service_id, exc.retry_after_seconds, exc.status_code,
            )
            raise self.retry(exc=exc, countdown=exc.retry_after_seconds)
        logger.error("scan_repo_task non-retryable github error service=%s: %s", service_id, exc)
        return {"status": "error", "retryable": False, "error": str(exc)}
    except ServiceNotFoundError as exc:
        logger.warning("scan_repo_task: service %s not found, skipping", exc)
        return {"status": "skipped", "reason": "service not found"}
    except Exception as exc:
        logger.exception("scan_repo_task unexpected error service=%s", service_id)
        return {"status": "error", "retryable": False, "error": str(exc)}

