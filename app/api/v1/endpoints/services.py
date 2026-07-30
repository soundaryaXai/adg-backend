import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis.service import run_drift_detection
from app.api.deps import get_current_org
from app.database import get_db
from app.models.organization import Organization
from app.models.service import Service
from app.schemas.drift_event import DriftEventRead
from app.schemas.service import ServiceCreate, ServiceRead, ServiceTopologyRead, TopologyUpdate

router = APIRouter(prefix="/services", tags=["services"])


@router.get("", response_model=list[ServiceRead])
async def list_services(
    org: Organization = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> list[Service]:
    result = await db.execute(select(Service).where(Service.organization_id == org.id))
    return list(result.scalars().all())


@router.post("", response_model=ServiceRead, status_code=status.HTTP_201_CREATED)
async def create_service(
    payload: ServiceCreate,
    org: Organization = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> Service:
    service = Service(organization_id=org.id, **payload.model_dump())
    db.add(service)
    await db.commit()
    await db.refresh(service)
    return service


@router.get("/{service_id}", response_model=ServiceRead)
async def get_service(
    service_id: uuid.UUID,
    org: Organization = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> Service:
    service = await _get_org_service(db, org.id, service_id)
    return service


@router.get("/{service_id}/topology", response_model=ServiceTopologyRead)
async def get_service_topology(
    service_id: uuid.UUID,
    org: Organization = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> Service:
    """Returns the declared vs. live topology graph fragments side by side
    so the frontend can render both and highlight the diff."""
    service = await _get_org_service(db, org.id, service_id)
    return service


@router.put("/{service_id}/topology/declared", response_model=ServiceTopologyRead)
async def set_declared_topology(
    service_id: uuid.UUID,
    payload: TopologyUpdate,
    org: Organization = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> Service:
    """Overwrites the declared-topology fragment. Called by the diagram/ADR
    ingestion pipeline in production; exposed directly here so it can also
    be driven by CI, a CLI, or manual testing."""
    service = await _get_org_service(db, org.id, service_id)
    service.declared_topology = payload.model_dump()
    await db.commit()
    await db.refresh(service)
    return service


@router.put("/{service_id}/topology/live", response_model=ServiceTopologyRead)
async def set_live_topology(
    service_id: uuid.UUID,
    payload: TopologyUpdate,
    org: Organization = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> Service:
    """Overwrites the live-topology fragment. Called by the static-analysis
    ingestion pipeline in production."""
    service = await _get_org_service(db, org.id, service_id)
    service.live_topology = payload.model_dump()
    await db.commit()
    await db.refresh(service)
    return service


@router.post("/{service_id}/drift/compute", response_model=list[DriftEventRead])
async def compute_drift_for_service(
    service_id: uuid.UUID,
    org: Organization = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> list:
    """Runs the drift-diff algorithm against this service's current
    declared vs. live topology and persists any new findings. This is the
    synchronous, on-demand version of what ingestion will trigger
    automatically on every push once the ingestion service exists."""
    service = await _get_org_service(db, org.id, service_id)
    return await run_drift_detection(db, service)


async def _get_org_service(db: AsyncSession, org_id: uuid.UUID, service_id: uuid.UUID) -> Service:
    result = await db.execute(
        select(Service).where(Service.id == service_id, Service.organization_id == org_id)
    )
    service = result.scalar_one_or_none()
    if not service:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Service not found")
    return service
