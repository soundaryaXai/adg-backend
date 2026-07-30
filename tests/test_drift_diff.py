from app.analysis.diff import compute_drift
from app.analysis.graph import ArchitectureGraph
from app.analysis.severity import classify


def test_alignment_ignores_naming_convention_differences():
    """'Payment Gateway' and 'payment-gateway' must be recognized as the
    same node, or every service would drift on every scan just from
    naming-convention mismatches between the diagram and the code."""
    declared = ArchitectureGraph.from_dict({
        "nodes": [{"id": "payment-gateway", "type": "external", "boundary": "public"}],
        "edges": [{"source": "checkout-svc", "target": "payment-gateway"}],
    })
    live = ArchitectureGraph.from_dict({
        "nodes": [{"id": "Payment Gateway", "type": "external", "boundary": "public"}],
        "edges": [{"source": "checkout-svc", "target": "Payment Gateway"}],
    })

    findings = compute_drift(declared, live)
    assert findings == []


def test_new_edge_into_sensitive_boundary_is_boundary_violation():
    declared = ArchitectureGraph.from_dict({"nodes": [], "edges": []})
    live = ArchitectureGraph.from_dict({
        "nodes": [{"id": "legacy-ledger", "type": "datastore", "boundary": "pci"}],
        "edges": [{"source": "checkout-svc", "target": "legacy-ledger"}],
    })

    findings = compute_drift(declared, live)
    types = {f.finding_type.value for f in findings}
    assert "boundary_violation" in types

    violation = next(f for f in findings if f.finding_type.value == "boundary_violation")
    assert classify(violation).value == "critical"


def test_removed_declared_edge_is_flagged():
    declared = ArchitectureGraph.from_dict({
        "nodes": [],
        "edges": [{"source": "checkout-svc", "target": "notifications-svc"}],
    })
    live = ArchitectureGraph.from_dict({"nodes": [], "edges": []})

    findings = compute_drift(declared, live)
    assert len(findings) == 1
    assert findings[0].finding_type.value == "dependency_removed"
    assert classify(findings[0]).value == "major"


def test_identical_graphs_produce_no_drift():
    graph = ArchitectureGraph.from_dict({
        "nodes": [{"id": "search-cache", "type": "cache", "boundary": "internal"}],
        "edges": [{"source": "search-svc", "target": "search-cache"}],
    })
    assert compute_drift(graph, graph) == []
