import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.drift_event import DriftSeverity, DriftType
from app.schemas.common import ORMBase


class DriftEventRead(ORMBase):
    id: uuid.UUID
    display_id: str
    service_id: uuid.UUID
    drift_type: DriftType
    severity: DriftSeverity
    title: str
    description: str | None
    diff_payload: dict
    detected_at: datetime
    resolved_at: datetime | None
    resolution_reason: str | None
    linked_adr_id: uuid.UUID | None


class DriftEventResolve(BaseModel):
    resolution_reason: str = Field(..., pattern=r"^(adr_linked|reverted|waived)$")
    linked_adr_id: uuid.UUID | None = None
    note: str | None = Field(None, max_length=2000)
