"""
Team maps to whatever ownership grouping the org already uses (CODEOWNERS,
a service catalog, PagerDuty schedules). Drift events and ADRs route to a
team so digests and CI checks reach the right people, not a firehose to
everyone.
"""

import uuid

from sqlalchemy import ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Team(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "teams"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slack_channel: Mapped[str | None] = mapped_column(String(255), nullable=True)
    codeowners_handle: Mapped[str | None] = mapped_column(String(255), nullable=True)

    organization: Mapped["Organization"] = relationship(back_populates="teams")
    services: Mapped[list["Service"]] = relationship(back_populates="owning_team")

    def __repr__(self) -> str:
        return f"<Team {self.name}>"
