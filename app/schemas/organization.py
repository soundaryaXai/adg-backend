import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import ORMBase


class OrganizationCreate(BaseModel):
    name: str = Field(..., max_length=255)
    slug: str = Field(..., max_length=100, pattern=r"^[a-z0-9-]+$")


class OrganizationRead(ORMBase):
    id: uuid.UUID
    name: str
    slug: str
    plan: str
    created_at: datetime
