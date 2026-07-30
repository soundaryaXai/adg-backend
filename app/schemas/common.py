"""Shared Pydantic base — every response schema reads from ORM attributes."""

from pydantic import BaseModel, ConfigDict


class ORMBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)
