"""
ADR lifecycle: proposed -> accepted -> (optionally) superseded / deprecated.
`supersedes_id` is a self-referential FK so we can walk the chain of
decisions on a topic forward and backward — e.g. "what replaced this?" and
"what did this replace?".
"""

import enum
import uuid

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, str_enum


class ADRStatus(str, enum.Enum):
    PROPOSED = "proposed"
    ACCEPTED = "accepted"
    SUPERSEDED = "superseded"
    DEPRECATED = "deprecated"


class ADR(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "adrs"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    service_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("services.id", ondelete="SET NULL"), nullable=True
    )

    # Human-readable sequence number shown in the UI, e.g. "ADR-042".
    display_id: Mapped[str] = mapped_column(String(20), nullable=False, index=True)

    title: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[ADRStatus] = mapped_column(
        str_enum(ADRStatus, "adr_status"), nullable=False, default=ADRStatus.PROPOSED
    )

    context: Mapped[str] = mapped_column(Text, nullable=False, default="")
    decision: Mapped[str] = mapped_column(Text, nullable=False, default="")
    consequences: Mapped[str] = mapped_column(Text, nullable=False, default="")
    alternatives_considered: Mapped[str] = mapped_column(Text, nullable=False, default="")

    generated_by_ai: Mapped[bool] = mapped_column(default=False, nullable=False)
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    linked_pr_urls: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False, default=list)
    linked_doc_urls: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False, default=list)

    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("adrs.id", ondelete="SET NULL"), nullable=True
    )

    service: Mapped["Service"] = relationship()
    supersedes: Mapped["ADR"] = relationship(remote_side="ADR.id")

    def __repr__(self) -> str:
        return f"<ADR {self.display_id}: {self.title[:40]}>"
