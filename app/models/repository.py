"""
Repository represents one connected source-control repo. Credentials are
never stored here directly — `install_ref` points at the GitHub App
installation (or GitLab equivalent) so the actual token exchange happens
through the provider's short-lived-token flow, not a static PAT sitting in
our database.
"""

import enum
import uuid

from sqlalchemy import Boolean, ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, str_enum


class SCMProvider(str, enum.Enum):
    GITHUB = "github"
    GITLAB = "gitlab"
    BITBUCKET = "bitbucket"


class Repository(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "repositories"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[SCMProvider] = mapped_column(
        str_enum(SCMProvider, "scm_provider"), nullable=False
    )
    external_id: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(500), nullable=False)  # e.g. "acme/checkout-svc"
    default_branch: Mapped[str] = mapped_column(String(255), nullable=False, default="main")
    install_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_synced_commit_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)

    organization: Mapped["Organization"] = relationship(back_populates="repositories")
    services: Mapped[list["Service"]] = relationship(back_populates="repository")

    def __repr__(self) -> str:
        return f"<Repository {self.full_name}>"
