"""
Service is the central entity the rest of the system hangs off: drift
events, ADRs, and API contracts all reference a service. `declared_topology`
and `live_topology` are stored as JSONB graph fragments (nodes/edges local
to this service) rather than separate tables, since they're written and
read as whole documents by the analysis engine and don't need relational
querying on their own — but they're indexed by service so drift diffing
can pull both sides quickly.
"""

import uuid

from sqlalchemy import Float, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Service(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "services"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    repository_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("repositories.id", ondelete="SET NULL"), nullable=True
    )
    owning_team_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("teams.id", ondelete="SET NULL"), nullable=True
    )

    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(String(2000), nullable=True)

    # Graph fragments — see module docstring.
    declared_topology: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    live_topology: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    health_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    repository: Mapped["Repository"] = relationship(back_populates="services")
    owning_team: Mapped["Team"] = relationship(back_populates="services")
    drift_events: Mapped[list["DriftEvent"]] = relationship(back_populates="service")
    api_contracts: Mapped[list["APIContract"]] = relationship(back_populates="service")

    def __repr__(self) -> str:
        return f"<Service {self.name}>"
