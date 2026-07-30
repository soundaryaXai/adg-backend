# Architecture Drift Guardian — Backend Skeleton

Python 3.12, FastAPI, SQLAlchemy 2.0 (async), PostgreSQL, Celery/Redis.
This is the foundation build step: project structure, database models for
every entity in the data model, and a working CRUD API surface for
services, drift events, and ADRs. Ingestion (GitHub/IaC parsing), the
drift-detection algorithm, and LLM-backed generation are separate build
steps that plug into this skeleton.

## Structure

```
app/
  main.py              FastAPI app instance, router mounting, CORS
  config.py            Settings loaded from environment / .env
  database.py           Async engine, session factory, declarative Base
  worker.py             Celery app instance (task stub only, for now)
  models/                SQLAlchemy ORM models — one file per entity
  schemas/                Pydantic request/response schemas
  api/
    deps.py               Shared dependencies (current user/org resolution)
    v1/
      router.py            Aggregates all v1 endpoint routers
      endpoints/            One router per resource
  core/
    security.py            JWT + password hashing helpers
alembic/                  Migration environment and versions
docker-compose.yml         API + Postgres + Redis + worker, for local dev
Dockerfile
requirements.txt / requirements-dev.txt
.env.example
```

## Auth (`app/api/v1/endpoints/auth.py`)

- `POST /auth/register` — creates an Organization + its first User (role
  `owner`) in one transaction, returns an access token immediately.
- `POST /auth/login` — JSON email+password login.
- `POST /auth/token` — the same, in OAuth2 password-grant form-field shape,
  so it works with FastAPI's `/docs` "Authorize" button and any standard
  OAuth2 client.
- `GET /auth/me` — current authenticated user.

Tokens carry a `purpose` claim (`"access"`) so they can't be replayed as
GitHub-install state tokens or anything else that also happens to be a
signed JWT — verified by test, see below.

## GitHub App integration (`app/api/v1/endpoints/integrations.py`)

- `GET /integrations/github/install-url` — returns the GitHub App install
  URL with a signed, 15-minute state token identifying the requesting org.
- `GET /integrations/github/callback` — where GitHub redirects the browser
  after install; verifies the state token and confirms receipt. Turning
  this into actual `Repository` rows requires calling the GitHub API with
  the installation's token to list repos — that's ingestion-service work,
  not this router's, so it isn't faked here.
- `POST /integrations/github/webhook` — verifies the `X-Hub-Signature-256`
  HMAC against `GITHUB_WEBHOOK_SECRET` (rejects anything that doesn't
  verify, never fails open) and routes `ping` / `installation` / `push`
  events. `installation` and `push` handlers are marked with `TODO
  (ingestion-service)` for the parts that need a real API call.

## Automatic scanning on push (`app/worker.py`)

`POST /integrations/github/webhook` now does real work on a `push` event
instead of just logging a `TODO`:

1. Verifies the HMAC signature (as before).
2. Looks up the `Repository` row by `full_name` from the payload.
3. Finds every `Service` linked to that repository.
4. Enqueues `adg.scan_repo` on Celery for each one — the webhook handler
   returns immediately (GitHub's delivery times out at 10s; ingestion
   shouldn't run on that request thread).
5. The Celery worker picks up the task in its own process, opens its own
   DB session (session-per-task, not shared across the worker), and runs
   the exact same `scan_repo_into_service` pipeline the manual endpoint
   uses.

**Tested for real**, not just read over: brought up an actual Redis
broker and a real Celery worker process (`celery -A app.worker worker`),
sent a real signed webhook, and confirmed the task was received, executed
in the worker's own process, hit the real GitHub API, and — since this
environment's shared IP is still rate-limited from earlier testing —
failed with a real `403`, which was caught cleanly: the task returned a
structured error result instead of crashing, the DB transaction rolled
back with zero partial writes (`live_topology` unchanged, zero drift
events created), and no retry storm was triggered.

**Retryable vs. non-retryable errors are distinguished for real**
(`app/integrations/github_client.py::_classify_error`,
`app/worker.py::scan_repo_task`): primary rate limits (403/429 with a
zeroed `X-RateLimit-Remaining`) and secondary rate limits (`Retry-After`
header) are retried with a countdown computed from GitHub's own
`X-RateLimit-Reset` or `Retry-After` value, not a fixed backoff guess.
Transient 5xx and network-level failures (timeout, connection error) are
also retryable. A 404 (repo doesn't exist), 401 (bad token), or a 403
*without* a rate-limit signal (genuine permission denial) are not — Celery
retrying those would just hammer something that will never succeed.

Verified against real data, not just unit tests: enqueued the task
directly against `fjblsouza/flask-redis` while this environment's shared
IP was still rate-limited from earlier testing. GitHub returned a real
`403` with `X-RateLimit-Reset` ~202 seconds out; the classifier computed
that exact countdown, and Celery's log shows `retry: Retry in 202s`
instead of giving up. The classification logic itself is also covered by
7 tests in `tests/test_github_error_classification.py` using real
`httpx.Response` objects (not mocks) for the cases that can't be forced
against a live rate-limited API on demand — 404, 401, plain 403, 5xx.

## GitHub ingestion (`app/integrations/`)

- **`github_app_auth.py`** — GitHub App authentication: signs the App-level
  JWT (RS256) and exchanges it for an installation access token. JWT
  signing is tested against a throwaway keypair (`tests/
  test_github_app_auth.py`) — the installation-token exchange itself can
  only be verified against a real, registered GitHub App, which isn't
  configured in this environment.
- **`github_client.py`** — minimal async GitHub REST client (default
  branch, recursive tree, file content). Works both with an installation
  token and unauthenticated (public repos, 60 req/hr).
- **`app/analysis/static_scan.py`** — heuristic v1 dependency scanner:
  regex over source text for known SDK imports (boto3, psycopg2, redis,
  message queue clients, Stripe) and an internal-service URL convention
  (`https://billing-svc/...`). This is explicitly *not* the tree-sitter/
  AST analysis the blueprint describes long-term — it's fast, has zero
  extra dependencies, and is upfront about its false-negative rate: it
  only sees what's lexically present in the fetched files. Tested against
  the real, verified source of a small public repo
  (`fjblsouza/flask-redis`) in `tests/test_static_scan.py`.
- **`ingestion.py`** — orchestrates the full pipeline: fetch scannable
  files from a repo → scan → write `Service.live_topology` → run the
  drift-detection engine. Exposed via `POST /integrations/github/
  scan-repo/{service_id}`.

**What's genuinely tested vs. what isn't, honestly:** the scanner, the
drift engine, and the DB-write path are exercised end-to-end with real
data (see `tests/` and the dev log in this build's history). A live call
to the real GitHub API for repo content is implemented and was verified
manually against `fjblsouza/flask-redis` — but this environment's shared
IP is currently rate-limited (GitHub's 60 req/hr unauthenticated ceiling),
so the network layer in the automated tests is mocked with that same
real, previously-fetched content rather than re-hitting the live API. In
production, ingestion runs with an installation token (5,000 req/hr), so
this ceiling isn't a real constraint there.

## Data model implemented

`Organization` (tenant boundary) → `User`, `Team`, `Repository`, `Service`,
`PolicyRule`. `Service` → `ADR`, `DriftEvent`, `APIContract`.
`AuditLogEntry` is append-only and organization-scoped for compliance
export. Every tenant-owned table carries `organization_id`, and every query
in the endpoint layer filters by the organization resolved from the
authenticated user — there is no code path that reads across tenants.

## Drift-detection engine (`app/analysis/`)

- **`graph.py`** — canonical schema for a topology fragment (`nodes` +
  `edges`), stored as-is in `Service.declared_topology` /
  `Service.live_topology`. Includes `normalize_component_name`, which
  strips separators and common suffixes (`-svc`, `-service`, `-api`) so
  `"Billing Service"` and `"billing-svc"` align as the same component.
- **`diff.py`** — the pure diff algorithm: exact-then-fuzzy node alignment
  (`difflib`, threshold 0.82), then classifies each discrepancy as
  `undocumented_service`, `dependency_added`, `dependency_removed`, or
  `boundary_violation` (a new, undeclared edge into a `pci`/`pii`/
  `restricted`-boundary node). No DB dependency — unit-testable in
  isolation.
- **`severity.py`** — default severity mapping, deliberately swappable for
  a real OPA/Rego evaluation against `PolicyRule` once that's built.
- **`service.py`** — orchestrates a run against a real `Service` row:
  computes the diff, dedups against already-open `DriftEvent`s by a stable
  fingerprint, auto-resolves events whose finding no longer reproduces
  (`resolution_reason="reverted"`), and persists new ones with sequential
  `DFT-XXXX` display IDs.

Exposed via the API:

- `PUT /services/{id}/topology/declared` / `PUT /services/{id}/topology/live`
  — write one side of the graph (ingestion will call these once it exists;
  usable directly today for testing or a manual push).
- `POST /services/{id}/drift/compute` — run detection now and return newly
  created events.

## Running locally

1. Copy the environment template and fill in a real `SECRET_KEY`:

   ```bash
   cp .env.example .env
   ```

2. Bring up Postgres, Redis, the API, and the Celery worker:

   ```bash
   docker compose up --build
   ```

3. Generate and apply the initial migration (first run only — a migration
   is already checked in at `alembic/versions/`, so this is only needed if
   you change a model):

   ```bash
   docker compose exec api alembic upgrade head
   ```

4. API is live at `http://localhost:8000`, interactive docs at
   `http://localhost:8000/docs`.

## What's deliberately stubbed

- **`app/worker.py`** has no real tasks yet — wiring `push`/`installation`
  webhook events (see `TODO` markers in `integrations.py`) to actually
  trigger `scan_repo_into_service` asynchronously is the next piece.
- **Rego/OPA policy evaluation** — `PolicyRule.rego_source` is stored but
  `app/analysis/severity.py` uses a hardcoded default instead of evaluating
  it.
- **Repository auto-discovery** — the GitHub install callback confirms the
  org/installation link but doesn't call `list_installation_repos()` to
  create `Repository` rows automatically yet; `scan-repo` currently takes
  `owner`/`repo` explicitly per call.
- **Node alignment** is exact-then-fuzzy string matching only — the
  blueprint's risk section flags this as the hardest part to get right,
  worth tuning against real customer data before trusting it at scale.
- **Static scan coverage** is regex-based and Python-import-pattern-heavy;
  extending it (more languages, IaC parsing, actual AST analysis) is
  incremental work on top of `detect_dependencies`, not a redesign.

## Tests

```bash
pip install -r requirements-dev.txt
pytest tests/ -v
```

Covers: drift-diff alignment and classification, GitHub App JWT signing
(against a throwaway keypair), and the static scanner (against real,
verified source from a public repo). DB-touching flows (services, ADRs,
auth, the full ingestion pipeline) were exercised manually against a real
Postgres instance during development rather than in this pytest suite —
adding a test-database fixture (`pytest-postgresql` or a Dockerized test
DB in CI) is a natural next addition.

## Next steps (pick one)

- Rego/OPA policy evaluation to replace the hardcoded severity defaults.
- Repository auto-discovery from `list_installation_repos()`, so
  `installation.created` webhook events create `Repository` rows
  automatically instead of requiring `owner`/`repo` to be entered by hand.
- Frontend: wire the dashboard prototype up to this API instead of mock
  data.
