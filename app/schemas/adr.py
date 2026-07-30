import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.adr import ADRStatus
from app.schemas.common import ORMBase


class ADRCreate(BaseModel):
    service_id: uuid.UUID | None = None
    title: str = Field(..., max_length=500)
    context: str = ""
    decision: str = ""
    consequences: str = ""
    alternatives_considered: str = ""
    linked_pr_urls: list[str] = Field(default_factory=list)
    linked_doc_urls: list[str] = Field(default_factory=list)


class ADRUpdate(BaseModel):
    title: str | None = Field(None, max_length=500)
    status: ADRStatus | None = None
    context: str | None = None
    decision: str | None = None
    consequences: str | None = None
    alternatives_considered: str | None = None


class ADRRead(ORMBase):
    id: uuid.UUID
    display_id: str
    service_id: uuid.UUID | None
    title: str
    status: ADRStatus
    context: str
    decision: str
    consequences: str
    alternatives_considered: str
    generated_by_ai: bool
    linked_pr_urls: list[str]
    linked_doc_urls: list[str]
    supersedes_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
