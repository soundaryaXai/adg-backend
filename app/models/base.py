"""
Shared base and mixins.

Every table in the system gets a UUID primary key (never an auto-increment
int — safe to generate client-side, safe to expose in URLs, and merges
cleanly if we ever need to shard or migrate data between environments) and
created_at / updated_at timestamps.
"""

import uuid
from datetime import datetime
from enum import Enum as PyEnum

from sqlalchemy import DateTime, Enum, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

__all__ = ["Base", "UUIDPrimaryKeyMixin", "TimestampMixin", "str_enum"]


def str_enum(enum_cls: type[PyEnum], name: str) -> Enum:
    """SQLAlchemy's Enum type stores the Python member *name* (e.g.
    "CRITICAL") by default, not its `.value` ("critical"). That silently
    diverges from every lowercase string used elsewhere — Rego policy
    conditions, query filters, API examples — and trips up anyone who runs
    a raw SQL query expecting the value they see in the API. This helper
    makes the column store `.value` instead, so the DB, the API, and any
    policy code all agree on the same casing.
    """
    return Enum(enum_cls, name=name, values_callable=lambda cls: [e.value for e in cls])


class UUIDPrimaryKeyMixin:
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
