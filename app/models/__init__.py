"""
Import every model here so Alembic's autogenerate can discover them via
Base.metadata, and so the rest of the app can do `from app.models import X`.
"""

from app.models.adr import ADR, ADRStatus
from app.models.api_contract import APIContract, ContractDiffType
from app.models.audit_log import AuditLogEntry
from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.drift_event import DriftEvent, DriftSeverity, DriftType
from app.models.organization import Organization
from app.models.policy_rule import PolicyRule
from app.models.repository import Repository
from app.models.service import Service
from app.models.team import Team
from app.models.user import OrgRole, User

__all__ = [
    "Base",
    "TimestampMixin",
    "UUIDPrimaryKeyMixin",
    "Organization",
    "User",
    "OrgRole",
    "Team",
    "Repository",
    "Service",
    "ADR",
    "ADRStatus",
    "DriftEvent",
    "DriftSeverity",
    "DriftType",
    "APIContract",
    "ContractDiffType",
    "PolicyRule",
    "AuditLogEntry",
]
