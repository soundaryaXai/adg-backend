"""
PolicyRule holds org-defined policy-as-code (Rego, evaluated via OPA) that
the analysis engine runs against every DriftEvent to assign severity and
decide whether it should block a PR check. Storing the raw Rego source
(rather than a bespoke rules DSL) means orgs can test policies with the
standard `opa eval` tooling before they're ever uploaded here.
"""

import uuid

from sqlalchemy import Boolean, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class PolicyRule(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "policy_rules"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    rego_source: Mapped[str] = mapped_column(Text, nullable=False)
    is_blocking: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    organization: Mapped["Organization"] = relationship(back_populates="policy_rules")

    def __repr__(self) -> str:
        return f"<PolicyRule {self.name}>"
