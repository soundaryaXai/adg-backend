"""
APIContract stores one generated spec version per service per commit.
Breaking-change classification is computed deterministically by the
analysis engine (not the LLM) when a new version is generated, and stored
alongside so the UI never has to recompute it.
"""

import enum
import uuid

from sqlalchemy import ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, str_enum


class ContractDiffType(str, enum.Enum):
    NONE = "none"
    NON_BREAKING = "non_breaking"
    BREAKING = "breaking"


class APIContract(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "api_contracts"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    service_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("services.id", ondelete="CASCADE"), nullable=False
    )

    spec_format: Mapped[str] = mapped_column(String(20), nullable=False, default="openapi")  # openapi | asyncapi | protobuf
    version: Mapped[str] = mapped_column(String(50), nullable=False)
    spec: Mapped[dict] = mapped_column(JSONB, nullable=False)
    generated_from_commit: Mapped[str] = mapped_column(String(64), nullable=False)

    diff_type: Mapped[ContractDiffType] = mapped_column(
        str_enum(ContractDiffType, "contract_diff_type"), nullable=False, default=ContractDiffType.NONE
    )
    diff_summary: Mapped[str | None] = mapped_column(String(2000), nullable=True)

    service: Mapped["Service"] = relationship(back_populates="api_contracts")

    def __repr__(self) -> str:
        return f"<APIContract {self.service_id} v{self.version}>"
