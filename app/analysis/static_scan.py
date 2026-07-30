"""
Heuristic v1 static-dependency scanner.

This is deliberately NOT the tree-sitter/AST-based analysis the blueprint
describes as the eventual approach — that's a bigger build (multi-language
grammars, call-graph resolution) that deserves its own iteration. This is
regex-over-source-text: fast, zero extra dependencies, catches the common
cases (SDK imports, hardcoded internal-service URLs), and is honest about
its false-negative rate — it will miss dynamically constructed clients,
dependency-injected connections, and anything not lexically present in the
scanned files.

Output shape matches app.analysis.graph.ArchitectureGraph so it can be
written straight into Service.live_topology and diffed against the
declared graph by the existing drift-detection engine.
"""

from __future__ import annotations

import re

# (regex, node, protocol) — first match per pattern per file is enough;
# we care whether the dependency exists at all, not how many times.
_SDK_PATTERNS: list[tuple[re.Pattern, dict, str]] = [
    (re.compile(r"\bimport\s+boto3\b"), {"id": "aws", "type": "external", "boundary": "public"}, "aws-sdk"),
    (
        re.compile(r"\bimport\s+psycopg2\b|create_engine\(\s*[\"']postgres"),
        {"id": "postgres-db", "type": "datastore", "boundary": "internal"},
        "postgres",
    ),
    (
        re.compile(r"\bimport\s+pymongo\b|MongoClient\("),
        {"id": "mongo-db", "type": "datastore", "boundary": "internal"},
        "mongodb",
    ),
    (
        re.compile(r"\bimport\s+redis\b|StrictRedis\("),
        {"id": "redis-cache", "type": "cache", "boundary": "internal"},
        "redis",
    ),
    (
        re.compile(r"\bimport\s+pika\b|\bkombu\b|KafkaProducer\(|KafkaConsumer\("),
        {"id": "message-queue", "type": "queue", "boundary": "internal"},
        "amqp",
    ),
    (
        re.compile(r"\bstripe\b.*api_key|\bimport\s+stripe\b"),
        {"id": "stripe", "type": "external", "boundary": "pci"},
        "https",
    ),
]

# Internal-service URL convention: hostnames ending in -svc / -service,
# e.g. http://billing-svc:8080 or https://notifications-service.internal.
_INTERNAL_SERVICE_URL = re.compile(
    r"https?://([a-z0-9][a-z0-9-]*-(?:svc|service))(?:[:/]|['\"])", re.IGNORECASE
)


def detect_dependencies(files: dict[str, str]) -> dict:
    """`files` maps repo-relative path -> file content (already fetched).
    Returns a dict in ArchitectureGraph shape: {"nodes": [...], "edges": [...]}.
    """
    nodes_by_id: dict[str, dict] = {}
    edges: set[tuple[str, str, str]] = set()  # (target_id, protocol, source_marker) dedup key

    all_text = "\n".join(files.values())

    for pattern, node, protocol in _SDK_PATTERNS:
        if pattern.search(all_text):
            nodes_by_id[node["id"]] = node
            edges.add((node["id"], protocol, "sdk"))

    for match in _INTERNAL_SERVICE_URL.finditer(all_text):
        service_id = match.group(1).lower()
        nodes_by_id.setdefault(
            service_id, {"id": service_id, "type": "service", "boundary": "internal"}
        )
        edges.add((service_id, "http", "url"))

    edge_list = [
        {"source": "__self__", "target": target_id, "protocol": protocol}
        for target_id, protocol, _marker in edges
    ]

    return {"nodes": list(nodes_by_id.values()), "edges": edge_list}
