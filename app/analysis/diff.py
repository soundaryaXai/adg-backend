"""
The drift-diff algorithm.

Given a declared graph (parsed from diagrams/ADRs) and a live graph
(parsed from code/IaC/traces) for one service, produce a list of
DriftFinding — pure data, no DB or severity-policy dependency, so this
module can be unit tested and reused by both the sync API endpoint and
the async ingestion pipeline without touching a session.

Alignment strategy (see also the "Key Risks" section of the blueprint —
this is the hardest part to get right and the most likely to need
tuning against real customer repos):

  1. Exact match on normalized id (handles "Billing Service" vs
     "billing-svc").
  2. Fuzzy match via difflib on normalized id, threshold-gated, for
     everything exact matching missed (handles minor typos / rewordings,
     e.g. "legacy-ledger" vs "legacy-ledgr").
  3. Anything left unmatched on the live side is a genuinely new /
     undocumented component; anything left unmatched on the declared side
     alone doesn't produce a finding by itself (a documented-but-since-
     removed dependency only matters if the *edge* using it disappears,
     which dependency_removed already covers).
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from enum import Enum

from app.analysis.graph import SENSITIVE_BOUNDARIES, ArchitectureGraph, GraphEdge, GraphNode

FUZZY_MATCH_THRESHOLD = 0.82


class FindingType(str, Enum):
    DEPENDENCY_ADDED = "dependency_added"
    DEPENDENCY_REMOVED = "dependency_removed"
    BOUNDARY_VIOLATION = "boundary_violation"
    UNDOCUMENTED_SERVICE = "undocumented_service"


@dataclass
class DriftFinding:
    finding_type: FindingType
    fingerprint: str  # stable id for dedup across repeated diff runs
    title: str
    payload: dict = field(default_factory=dict)


def _align_node(node: GraphNode, candidates: list[GraphNode]) -> GraphNode | None:
    """Finds the best-matching node in `candidates` for `node`, or None."""
    exact = next((c for c in candidates if c.normalized_id == node.normalized_id), None)
    if exact:
        return exact

    if not candidates:
        return None
    best = difflib.get_close_matches(
        node.normalized_id,
        [c.normalized_id for c in candidates],
        n=1,
        cutoff=FUZZY_MATCH_THRESHOLD,
    )
    if not best:
        return None
    return next(c for c in candidates if c.normalized_id == best[0])


def compute_drift(declared: ArchitectureGraph, live: ArchitectureGraph) -> list[DriftFinding]:
    findings: list[DriftFinding] = []

    declared_edge_keys = {e.key() for e in declared.edges}
    live_edge_keys = {e.key() for e in live.edges}

    # --- undocumented / new components -------------------------------
    for live_node in live.nodes:
        if _align_node(live_node, declared.nodes) is None:
            findings.append(
                DriftFinding(
                    finding_type=FindingType.UNDOCUMENTED_SERVICE,
                    fingerprint=f"undocumented:{live_node.normalized_id}",
                    title=f"Undocumented component in live topology: '{live_node.id}'",
                    payload={"node": live_node.model_dump()},
                )
            )

    # --- edges present live but not declared --------------------------
    for edge in live.edges:
        if edge.key() in declared_edge_keys:
            continue
        target_node = live.node_by_normalized_id(edge.key()[1])
        crosses_sensitive_boundary = bool(
            target_node and target_node.boundary in SENSITIVE_BOUNDARIES
        )
        if crosses_sensitive_boundary:
            findings.append(
                DriftFinding(
                    finding_type=FindingType.BOUNDARY_VIOLATION,
                    fingerprint=f"boundary:{edge.key()[0]}->{edge.key()[1]}",
                    title=(
                        f"New call from '{edge.source}' to '{edge.target}' crosses a "
                        f"{target_node.boundary} boundary and isn't declared"
                    ),
                    payload={"edge": edge.model_dump(), "boundary": target_node.boundary},
                )
            )
        else:
            findings.append(
                DriftFinding(
                    finding_type=FindingType.DEPENDENCY_ADDED,
                    fingerprint=f"added:{edge.key()[0]}->{edge.key()[1]}",
                    title=f"New dependency: '{edge.source}' now calls '{edge.target}'",
                    payload={"edge": edge.model_dump()},
                )
            )

    # --- edges declared but no longer present live --------------------
    for edge in declared.edges:
        if edge.key() in live_edge_keys:
            continue
        findings.append(
            DriftFinding(
                finding_type=FindingType.DEPENDENCY_REMOVED,
                fingerprint=f"removed:{edge.key()[0]}->{edge.key()[1]}",
                title=f"Declared dependency no longer observed: '{edge.source}' -> '{edge.target}'",
                payload={"edge": edge.model_dump()},
            )
        )

    return findings
