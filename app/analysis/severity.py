"""
Default severity policy.

This is the hardcoded fallback used until an org has configured its own
PolicyRule (Rego, evaluated via OPA) — see the blueprint's Governance
section. Keeping a sane default here means drift detection is useful on
day one, before anyone has written a policy, while leaving room to
replace `classify` with an OPA evaluation call later without changing
anything upstream of it.
"""

from app.analysis.diff import DriftFinding, FindingType
from app.models.drift_event import DriftSeverity

_DEFAULT_SEVERITY: dict[FindingType, DriftSeverity] = {
    FindingType.BOUNDARY_VIOLATION: DriftSeverity.CRITICAL,
    FindingType.UNDOCUMENTED_SERVICE: DriftSeverity.MAJOR,
    FindingType.DEPENDENCY_REMOVED: DriftSeverity.MAJOR,
    FindingType.DEPENDENCY_ADDED: DriftSeverity.MINOR,
}


def classify(finding: DriftFinding) -> DriftSeverity:
    return _DEFAULT_SEVERITY.get(finding.finding_type, DriftSeverity.INFO)
