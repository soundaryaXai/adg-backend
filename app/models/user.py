"""
User accounts. Auth is org-scoped: a person can in principle belong to
multiple orgs, but for the MVP we keep it one-user-one-org and expand to a
join table (OrganizationMembership) later if multi-org membership is needed.
"""

import enum
import uuid

from sqlalchemy import ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, str_enum


class OrgRole(str, enum.Enum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"
    VIEWER = "viewer"


class User(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "users"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    hashed_password: Mapped[str | None] = mapped_column(String(255), nullable=True)
    role: Mapped[OrgRole] = mapped_column(
        str_enum(OrgRole, "org_role"), nullable=False, default=OrgRole.MEMBER
    )
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    sso_subject: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)

    organization: Mapped["Organization"] = relationship(back_populates="users")

    def __repr__(self) -> str:
        return f"<User {self.email}>"
