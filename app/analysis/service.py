"""
Orchestration layer between the pure diff algorithm (app/analysis/diff.py)
and the database. This is what the sync API endpoint and, later, the
Celery ingestion task both call.

Idempotency: re-running the diff for a service should not create duplicate
DriftEvents for the same underlying finding. Each DriftFinding carries a
stable `fingerprint`; we only insert a new row if no *open* DriftEvent with
that fingerprint already exists for this service. Symmetrically, if a
finding that was open no longer appears in the latest diff — because the
live change was reverted or the declared graph was updated to match — the
matching open event is auto-resolved with reason "reverted", closing the
loop without a human needing to hand-close it.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis.diff import DriftFinding, compute_drift
from app.analysis.graph import ArchitectureGraph
from app.analysis.severity import classify
from app.models.drift_event import DriftEvent, DriftType
from app.models.service import Service


async def _next_display_id_counter(db: AsyncSession, org_id: uuid.UUID) -> int:
    result = await db.execute(
        select(func.count()).select_from(DriftEvent).where(DriftEvent.organization_id == org_id)
    )
    return result.scalar_one()


async def run_drift_detection(db: AsyncSession, service: Service) -> list[DriftEvent]:
    """Computes drift for one service and reconciles it against the
    currently-open DriftEvent rows. Returns the events created by this run
    (does not return events that were left untouched or auto-resolved)."""

    declared = ArchitectureGraph.from_dict(service.declared_topology)
    live = ArchitectureGraph.from_dict(service.live_topology)
    findings: list[DriftFinding] = compute_drift(declared, live)
    findings_by_fingerprint = {f.fingerprint: f for f in findings}

    open_events_result = await db.execute(
        select(DriftEvent).where(
            DriftEvent.service_id == service.id,
            DriftEvent.resolved_at.is_(None),
        )
    )
    open_events = list(open_events_result.scalars().all())
    open_fingerprints = {e.diff_payload.get("fingerprint") for e in open_events}

    now = datetime.now(timezone.utc)
    created: list[DriftEvent] = []
    next_seq = await _next_display_id_counter(db, service.organization_id)

    # Auto-resolve open events whose finding no longer reproduces.
    for event in open_events:
        fp = event.diff_payload.get("fingerprint")
        if fp not in findings_by_fingerprint:
            event.resolved_at = now
            event.resolution_reason = "reverted"

    # Create events for findings that aren't already open.
    for finding in findings:
        if finding.fingerprint in open_fingerprints:
            continue
        severity = classify(finding)
        next_seq += 1
        display_id = f"DFT-{next_seq:04d}"
        event = DriftEvent(
            organization_id=service.organization_id,
            service_id=service.id,
            display_id=display_id,
            drift_type=DriftType(finding.finding_type.value),
            severity=severity,
            title=finding.title,
            diff_payload={**finding.payload, "fingerprint": finding.fingerprint},
            detected_at=now,
        )
        db.add(event)
        created.append(event)

    await db.commit()
    for event in created:
        await db.refresh(event)

    return created
