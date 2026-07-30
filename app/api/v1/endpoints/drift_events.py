import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_org, get_current_user
from app.database import get_db
from app.models.audit_log import AuditLogEntry
from app.models.drift_event import DriftEvent, DriftSeverity
from app.models.organization import Organization
from app.models.user import User
from app.schemas.drift_event import DriftEventRead, DriftEventResolve

router = APIRouter(prefix="/drift-events", tags=["drift-events"])


@router.get("", response_model=list[DriftEventRead])
async def list_drift_events(
    org: Organization = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
    severity: DriftSeverity | None = Query(default=None),
    open_only: bool = Query(default=True),
    service_id: uuid.UUID | None = Query(default=None),
) -> list[DriftEvent]:
    stmt = select(DriftEvent).where(DriftEvent.organization_id == org.id)
    if severity:
        stmt = stmt.where(DriftEvent.severity == severity)
    if open_only:
        stmt = stmt.where(DriftEvent.resolved_at.is_(None))
    if service_id:
        stmt = stmt.where(DriftEvent.service_id == service_id)
    stmt = stmt.order_by(DriftEvent.detected_at.desc())

    result = await db.execute(stmt)
    return list(result.scalars().all())


@router.get("/{drift_event_id}", response_model=DriftEventRead)
async def get_drift_event(
    drift_event_id: uuid.UUID,
    org: Organization = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> DriftEvent:
    return await _get_org_drift_event(db, org.id, drift_event_id)


@router.post("/{drift_event_id}/resolve", response_model=DriftEventRead)
async def resolve_drift_event(
    drift_event_id: uuid.UUID,
    payload: DriftEventResolve,
    org: Organization = Depends(get_current_org),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DriftEvent:
    """Marks a drift event resolved and writes an immutable audit trail
    entry — every waiver/resolution needs to be attributable for compliance
    export, per the audit-log design in the blueprint."""
    event = await _get_org_drift_event(db, org.id, drift_event_id)
    if event.resolved_at:
        raise HTTPException(status.HTTP_409_CONFLICT, "Drift event already resolved")

    event.resolved_at = datetime.now(timezone.utc)
    event.resolution_reason = payload.resolution_reason
    event.linked_adr_id = payload.linked_adr_id

    db.add(
        AuditLogEntry(
            organization_id=org.id,
            actor_user_id=user.id,
            action="drift_event.resolved",
            target_type="drift_event",
            target_id=event.id,
            metadata_json={"resolution_reason": payload.resolution_reason, "note": payload.note},
        )
    )
    await db.commit()
    await db.refresh(event)
    return event


async def _get_org_drift_event(
    db: AsyncSession, org_id: uuid.UUID, drift_event_id: uuid.UUID
) -> DriftEvent:
    result = await db.execute(
        select(DriftEvent).where(
            DriftEvent.id == drift_event_id, DriftEvent.organization_id == org_id
        )
    )
    event = result.scalar_one_or_none()
    if not event:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Drift event not found")
    return event
