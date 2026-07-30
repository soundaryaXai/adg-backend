import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

from app.models.user import OrgRole
from app.schemas.common import ORMBase


class RegisterRequest(BaseModel):
    """Signs up a brand-new organization plus its first (owner) user, in
    one step — there's no such thing as a user without an org in this
    system, so registration and org-creation are the same transaction."""

    org_name: str = Field(..., max_length=255)
    org_slug: str = Field(..., max_length=100, pattern=r"^[a-z0-9-]+$")
    full_name: str = Field(..., max_length=255)
    email: EmailStr
    password: str = Field(..., min_length=10, max_length=255)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class UserRead(ORMBase):
    id: uuid.UUID
    organization_id: uuid.UUID
    email: str
    full_name: str
    role: OrgRole
    is_active: bool
    created_at: datetime
