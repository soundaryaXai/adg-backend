"""JWT and password-hashing helpers, isolated so auth internals can change
without touching every call site."""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.config import get_settings

settings = get_settings()
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def create_access_token(user_id: uuid.UUID) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.access_token_expire_minutes)
    payload = {"sub": str(user_id), "exp": expire, "purpose": "access"}
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def create_state_token(org_id: uuid.UUID, purpose: str, expire_minutes: int = 15) -> str:
    """Short-lived signed token for carrying org identity through a
    redirect-based flow (e.g. GitHub App install) that we don't control
    the round trip of. Scoped with a `purpose` claim so a state token can
    never be replayed as an access token or vice versa."""
    expire = datetime.now(timezone.utc) + timedelta(minutes=expire_minutes)
    payload = {"org_id": str(org_id), "exp": expire, "purpose": purpose}
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def decode_state_token(token: str, expected_purpose: str) -> uuid.UUID:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])
    except JWTError as exc:
        raise ValueError("Invalid or expired state token") from exc
    if payload.get("purpose") != expected_purpose:
        raise ValueError("State token purpose mismatch")
    org_id = payload.get("org_id")
    if not org_id:
        raise ValueError("State token missing org_id")
    return uuid.UUID(org_id)


def decode_access_token(token: str) -> dict[str, Any]:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])
    except JWTError as exc:
        raise ValueError("Could not validate credentials") from exc
    if payload.get("purpose") != "access":
        raise ValueError("Token is not a valid access token")
    return payload
