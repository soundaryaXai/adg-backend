"""
DriftEvent is what the analysis engine writes every time the live topology
graph diverges from the declared one. `diff_payload` stores the actual
before/after graph fragment so the UI can render exactly what changed
without recomputing it, and `linked_adr_id` is set once someone explains
(and thereby resolves) the drift with a decision record.
"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, str_enum


class DriftSeverity(str, enum.Enum):
    CRITICAL = "critical"
    MAJOR = "major"
    MINOR = "minor"
    INFO = "info"


class DriftType(str, enum.Enum):
    DEPENDENCY_ADDED = "dependency_added"
    DEPENDENCY_REMOVED = "dependency_removed"
    BOUNDARY_VIOLATION = "boundary_violation"
    UNDOCUMENTED_SERVICE = "undocumented_service"
    CONTRACT_BREAKING_CHANGE = "contract_breaking_change"
    STALE_ADR = "stale_adr"


class DriftEvent(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "drift_events"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    service_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("services.id", ondelete="CASCADE"), nullable=False
    )

    display_id: Mapped[str] = mapped_column(String(20), nullable=False, index=True)  # "DFT-0231"
    drift_type: Mapped[DriftType] = mapped_column(str_enum(DriftType, "drift_type"), nullable=False)
    severity: Mapped[DriftSeverity] = mapped_column(
        str_enum(DriftSeverity, "drift_severity"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    diff_payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_reason: Mapped[str | None] = mapped_column(String(50), nullable=True)  # adr_linked / reverted / waived

    linked_adr_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("adrs.id", ondelete="SET NULL"), nullable=True
    )

    service: Mapped["Service"] = relationship(back_populates="drift_events")
    linked_adr: Mapped["ADR"] = relationship()

    def __repr__(self) -> str:
        return f"<DriftEvent {self.display_id} [{self.severity}]>"
