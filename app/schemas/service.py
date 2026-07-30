import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import ORMBase


class ServiceCreate(BaseModel):
    name: str = Field(..., max_length=255)
    description: str | None = Field(None, max_length=2000)
    repository_id: uuid.UUID | None = None
    owning_team_id: uuid.UUID | None = None


class ServiceRead(ORMBase):
    id: uuid.UUID
    name: str
    description: str | None
    repository_id: uuid.UUID | None
    owning_team_id: uuid.UUID | None
    health_score: float | None
    created_at: datetime
    updated_at: datetime


class ServiceTopologyRead(ORMBase):
    id: uuid.UUID
    name: str
    declared_topology: dict
    live_topology: dict


class TopologyUpdate(BaseModel):
    """Body for setting one side of a service's topology fragment. In
    production this is written by the ingestion pipeline (declared: parsed
    from diagrams-as-code / ADRs; live: parsed from static analysis / IaC),
    not typed by hand — but a direct write path is useful for testing and
    for orgs that want to push a topology fragment from their own tooling.
    """

    nodes: list[dict] = Field(default_factory=list)
    edges: list[dict] = Field(default_factory=list)


class ScanRepoRequest(BaseModel):
    """Triggers the ingestion pipeline for one repo, scoped to one
    service. `owner`/`repo` are the GitHub slugs (e.g. "octocat",
    "Hello-World"); `ref` defaults to the repo's default branch if
    omitted.
    """

    owner: str = Field(..., max_length=255)
    repo: str = Field(..., max_length=255)
    ref: str | None = None
    max_files: int = Field(default=40, ge=1, le=200)
