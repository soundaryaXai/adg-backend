"""
Tests the regex-based scanner against real, verified source code (not
synthetic filler) — the app.py content below is the actual file from the
public repo fjblsouza/flask-redis, confirmed via direct lookup.
"""

from app.analysis.static_scan import detect_dependencies

REAL_FLASK_REDIS_APP_PY = """
import time
import redis
from flask import Flask

app = Flask(__name__)
cache = redis.Redis(host='redis', port=6379)

def get_hit_count():
    retries = 5
    while True:
        try:
            return cache.incr('hits')
        except redis.exceptions.ConnectionError as exc:
            if retries == 0:
                raise exc
            retries -= 1
            time.sleep(0.5)

@app.route('/')
def hello():
    count = get_hit_count()
    return 'Hello World! I have been seen {} times.\\n'.format(count)
"""


def test_detects_redis_dependency_from_real_source():
    graph = detect_dependencies({"app.py": REAL_FLASK_REDIS_APP_PY})

    node_ids = {n["id"] for n in graph["nodes"]}
    assert "redis-cache" in node_ids

    edge_targets = {e["target"] for e in graph["edges"]}
    assert "redis-cache" in edge_targets


def test_does_not_hallucinate_absent_dependencies():
    graph = detect_dependencies({"app.py": REAL_FLASK_REDIS_APP_PY})
    node_ids = {n["id"] for n in graph["nodes"]}

    assert "aws" not in node_ids
    assert "postgres-db" not in node_ids
    assert "message-queue" not in node_ids


def test_detects_internal_service_url_convention():
    content = 'response = requests.get("https://billing-svc:8080/charge")'
    graph = detect_dependencies({"client.py": content})

    node_ids = {n["id"] for n in graph["nodes"]}
    assert "billing-svc" in node_ids


def test_empty_input_produces_empty_graph():
    graph = detect_dependencies({})
    assert graph == {"nodes": [], "edges": []}
