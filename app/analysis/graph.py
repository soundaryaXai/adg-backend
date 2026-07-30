"""
Canonical graph schema.

Both `Service.declared_topology` and `Service.live_topology` (JSONB columns)
are stored in this shape. A "fragment" is local to one service: it doesn't
attempt to represent the whole org's architecture in one blob, just the
nodes this service touches and the edges connecting them — which keeps
each document small and lets ingestion update one service at a time
without a global lock.

Example fragment:

    {
      "nodes": [
        {"id": "payment-gateway", "type": "external", "boundary": "public"},
        {"id": "legacy-ledger", "type": "datastore", "boundary": "pci"}
      ],
      "edges": [
        {"source": "checkout-svc", "target": "payment-gateway",
         "protocol": "https", "direction": "outbound"},
        {"source": "checkout-svc", "target": "legacy-ledger",
         "protocol": "postgres", "direction": "outbound"}
      ]
    }

The service's own name is implicit — it's whatever `Service.name` is — so
fragments only need to declare *other* nodes and the edges to/from them.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

# Boundaries that make an edge crossing into them worth extra scrutiny.
# Configurable per-org later via PolicyRule; hardcoded default for now.
SENSITIVE_BOUNDARIES = {"pci", "pii", "restricted"}

_SUFFIX_PATTERN = re.compile(r"[-_ ](svc|service|api|server)$")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def normalize_component_name(raw: str) -> str:
    """Normalizes a component name for alignment matching: lowercase,
    collapse separators, strip a trailing '-svc' / '-service' / '-api' /
    '-server' suffix. 'Billing Service' and 'billing-svc' both normalize
    to 'billing', so exact-match alignment catches the common naming-
    convention mismatch without needing fuzzy matching for it.
    """
    s = raw.strip().lower()
    s = _SUFFIX_PATTERN.sub("", s)
    s = _NON_ALNUM.sub("-", s).strip("-")
    return s


class GraphNode(BaseModel):
    id: str = Field(..., description="Component identifier as it appears in this fragment")
    type: str = Field(default="service", description="service | datastore | queue | cache | external")
    boundary: str = Field(default="none", description="none | public | internal | pci | pii | restricted")
    owner: str | None = None

    @property
    def normalized_id(self) -> str:
        return normalize_component_name(self.id)


class GraphEdge(BaseModel):
    source: str
    target: str
    protocol: str | None = None
    direction: str = Field(default="outbound", description="outbound | inbound")

    def key(self) -> tuple[str, str]:
        """Alignment key: normalized (source, target) pair. Protocol is
        deliberately excluded from the key — a protocol change on an
        existing edge is a smaller signal than the edge appearing or
        disappearing, and gets surfaced separately if needed rather than
        registering as a full dependency_added + dependency_removed pair.
        """
        return (normalize_component_name(self.source), normalize_component_name(self.target))


class ArchitectureGraph(BaseModel):
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)

    def node_by_normalized_id(self, normalized_id: str) -> GraphNode | None:
        for node in self.nodes:
            if node.normalized_id == normalized_id:
                return node
        return None

    @classmethod
    def from_dict(cls, data: dict) -> "ArchitectureGraph":
        return cls.model_validate(data or {"nodes": [], "edges": []})
