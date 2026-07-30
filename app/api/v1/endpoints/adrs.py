import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_org
from app.database import get_db
from app.models.adr import ADR, ADRStatus
from app.models.organization import Organization
from app.schemas.adr import ADRCreate, ADRRead, ADRUpdate

router = APIRouter(prefix="/adrs", tags=["adrs"])


@router.get("", response_model=list[ADRRead])
async def list_adrs(
    org: Organization = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
    status_filter: ADRStatus | None = Query(default=None, alias="status"),
    service_id: uuid.UUID | None = Query(default=None),
) -> list[ADR]:
    stmt = select(ADR).where(ADR.organization_id == org.id)
    if status_filter:
        stmt = stmt.where(ADR.status == status_filter)
    if service_id:
        stmt = stmt.where(ADR.service_id == service_id)
    stmt = stmt.order_by(ADR.created_at.desc())

    result = await db.execute(stmt)
    return list(result.scalars().all())


@router.post("", response_model=ADRRead, status_code=status.HTTP_201_CREATED)
async def create_adr(
    payload: ADRCreate,
    org: Organization = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ADR:
    display_id = await _next_display_id(db, org.id)
    adr = ADR(organization_id=org.id, display_id=display_id, **payload.model_dump())
    db.add(adr)
    await db.commit()
    await db.refresh(adr)
    return adr


@router.get("/{adr_id}", response_model=ADRRead)
async def get_adr(
    adr_id: uuid.UUID,
    org: Organization = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ADR:
    return await _get_org_adr(db, org.id, adr_id)


@router.patch("/{adr_id}", response_model=ADRRead)
async def update_adr(
    adr_id: uuid.UUID,
    payload: ADRUpdate,
    org: Organization = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ADR:
    adr = await _get_org_adr(db, org.id, adr_id)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(adr, field, value)
    await db.commit()
    await db.refresh(adr)
    return adr


async def _get_org_adr(db: AsyncSession, org_id: uuid.UUID, adr_id: uuid.UUID) -> ADR:
    result = await db.execute(select(ADR).where(ADR.id == adr_id, ADR.organization_id == org_id))
    adr = result.scalar_one_or_none()
    if not adr:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "ADR not found")
    return adr


async def _next_display_id(db: AsyncSession, org_id: uuid.UUID) -> str:
    """Sequential per-org ADR numbering, e.g. ADR-042. Fine at MVP scale;
    move to a DB sequence per-org if write concurrency ever makes the
    count-then-insert race a real problem."""
    result = await db.execute(select(func.count()).select_from(ADR).where(ADR.organization_id == org_id))
    count = result.scalar_one()
    return f"ADR-{count + 1:03d}"
