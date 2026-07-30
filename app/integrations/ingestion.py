"""
Ingestion orchestration.

Ties together the GitHub client, the static scanner, and the
already-built drift-detection engine into one pipeline:

    fetch source files -> detect_dependencies -> write live_topology
    -> run_drift_detection

This is what a Celery task (triggered by the `push` webhook) will call in
production; it's exposed synchronously via the API for now so it can be
tested and used directly before the async plumbing exists.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis.service import run_drift_detection
from app.analysis.static_scan import detect_dependencies
from app.integrations.github_client import GitHubClient
from app.models.drift_event import DriftEvent
from app.models.service import Service

# File extensions worth fetching content for. Keeps requests bounded and
# skips binary/asset noise that would never contain a dependency pattern.
_SCANNABLE_EXTENSIONS = (".py", ".js", ".ts", ".jsx", ".tsx", ".go", ".java", ".rb")


def _select_scannable_paths(tree: list[dict], max_files: int) -> list[str]:
    paths = [
        entry["path"]
        for entry in tree
        if entry.get("type") == "blob" and entry["path"].endswith(_SCANNABLE_EXTENSIONS)
    ]
    return paths[:max_files]


async def scan_repo_into_service(
    db: AsyncSession,
    service: Service,
    owner: str,
    repo: str,
    ref: str | None,
    max_files: int,
    github_token: str | None = None,
) -> dict:
    """Runs the full ingestion pipeline for one repo against one service.
    Returns a summary dict (files scanned, graph found, drift events
    created) rather than just mutating state silently, so the API/CLI
    caller can show the person what actually happened.
    """
    client = GitHubClient(token=github_token)

    resolved_ref = ref or await client.get_default_branch(owner, repo)
    tree = await client.get_repo_tree(owner, repo, resolved_ref)
    paths = _select_scannable_paths(tree, max_files)

    files: dict[str, str] = {}
    for path in paths:
        try:
            files[path] = await client.get_file_content(owner, repo, path, resolved_ref)
        except Exception:
            # A single unreadable file (submodule, LFS pointer, deleted
            # between tree fetch and content fetch) shouldn't abort the
            # whole scan — skip it and keep going.
            continue

    graph = detect_dependencies(files)
    # The scanner doesn't know the service's own name (kept it a pure
    # function of file contents) — substitute it in now.
    for edge in graph["edges"]:
        if edge["source"] == "__self__":
            edge["source"] = service.name

    service.live_topology = graph
    db.add(service)
    await db.commit()
    await db.refresh(service)

    created_events: list[DriftEvent] = await run_drift_detection(db, service)

    return {
        "ref": resolved_ref,
        "files_scanned": len(files),
        "files_found_in_tree": len(paths),
        "live_topology": graph,
        "drift_events_created": [e.display_id for e in created_events],
    }
