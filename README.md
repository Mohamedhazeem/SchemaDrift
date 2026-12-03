# SchemaDrift

**Autonomous Database Migration & Query Regression Guardian**

SchemaDrift is an agentic database reliability engineer that analyzes proposed PostgreSQL schema migrations, identifies breaking changes and operational risks, traces their impact across application code and database telemetry, and generates safer, testable migration plans for human approval.

> **Status: feature-complete through Phase 10 (Polish), pre-release.** The API, MCP
> server, sandbox runner, analysis pipeline, approval workflow and evaluation harness are
> implemented and tested. **No production database integration exists yet.** There is no
> production DB connector, no write/DDL tool, no arbitrary SQL endpoint, and no
> `EXPLAIN ANALYZE` path. The GitHub App HTTP adapter ships fail-closed behind an
> escalated approval gate; pinning real egress requires a recorded human decision.

## Measured status (this workspace, 2026-12-03)

Measured on the reference development machine (Linux, Python 3.13.17, PostgreSQL 18.7 via
Docker). These are smoke-level measurements on synthetic fixtures, not a production
benchmark; treat them as evidence the deterministic core works, not as latency claims.

| Gate / metric | Result |
|---|---|
| Python gates (ruff, ruff format, mypy, bandit) | clean (mypy: 97 files, strict) |
| pytest | 982 passed, 3 skipped (live-DB) |
| Frontend | lint, typecheck, 4 vitest tests, `next build` clean, Playwright e2e 3/3 |
| Offline eval harness (`schemadrift_eval.smoke`) | 14/14 fixtures pass |
| Offline scenario eval (`schemadrift_eval.scenarios`) | 62/62 fixtures pass |
| Offline retrieval eval (`schemadrift_eval.retrieval`) | recall@5 = 1.000 on 10 synthetic queries |
| Parser smoke latency (700 samples) | p50 0.04 ms, p95 0.12 ms |
| Parse+rules pipeline smoke latency (700 samples) | p50 0.10 ms, p95 0.21 ms; model cost $0.00 (deterministic path, no model calls) |
| Migrations | 0001–0010 apply cleanly on a fresh PostgreSQL 18.7 database; RLS enabled on 21 tables |
| Security gates | gitleaks clean; `pip-audit`, `bandit`, `npm audit --omit=dev` clean; no production-write path detected |
| Retention ADR | `docs/adr/0001-retention-approval-notification.md` reconciles 90-day retention with `docs/security.md` §9 |

Not yet measured: hazard recall/precision against the full 60-case golden benchmark
(62 cases now ship in `evals/scenarios/scenarios.jsonl` per ADR-0007; the Tier-0
`evals/golden/` migration remains future work), end-to-end latency with a real model
provider, sandbox sandbox-image behavior under adversarial load, and any
production-scale load test.

## Local development setup

Prerequisites: `uv`, Python 3.13.17, Node.js 24 LTS, and Docker with Compose (Docker is
only needed for the local PostgreSQL container).

```bash
# Backend toolchain (creates .venv from pyproject.toml / uv.lock)
uv sync --all-groups

# Local PostgreSQL 18.7 (on-demand container: starts only when you run it)
./scripts/dev-db.sh start

# Apply schema (first run, or after db/migrations changes)
DATABASE_URL=$(./scripts/dev-db.sh url) uv run alembic upgrade head

# Generate local dev auth keys (.env and apps/web/.env.local; git-ignored)
uv run python scripts/dev_auth_keys.py

# Seed the demo tenant/project/profile + one completed sample analysis
set -a && . ./.env && set +a
uv run python scripts/dev_seed.py

# API (http://127.0.0.1:8000)
./scripts/dev-api.sh

# Frontend (separate terminal) — http://localhost:3000
cd apps/web && npm ci && npm run dev
```

Open http://localhost:3000 and sign in with the credentials printed by
`scripts/dev_auth_keys.py` (defaults: `dev@schemadrift.local`). The landing page links to
the console; `/analyses` lists seeded and submitted analyses, `/analyses/new` submits a
migration (`.sql`, up to 1 MiB), and the detail page streams findings, evidence, and
limitations. The browser only ever talks to the Next.js app; BFF route handlers attach a
short-lived (2-minute, single-use `jti`) RS256 token when proxying to the API, which
verifies it (and your membership, via `app.resolve_active_membership`) on every request.

Run the whole loop headlessly (DB → migrate → seed → API → production build → Playwright):

```bash
./scripts/e2e.sh
```

The local database helper (`scripts/dev-db.sh`) manages a dedicated container,
`schemadrift-local-db`. It is strictly on-demand: it does **not** start at boot, does
not restart by itself, and is never started by any tool other than this script or an
explicit `docker compose up`. Start it when you work, stop it when you are done.

- `./scripts/dev-db.sh start` — start and wait for healthy; prints `DATABASE_URL`
  (default `postgresql://postgres:localdev@localhost:5433/schemadrift`; override with
  `LOCAL_DB_PORT` / `LOCAL_DB_PASSWORD`).
- `./scripts/dev-db.sh stop` — stop the container; the data volume is kept.
- `./scripts/dev-db.sh reset` — stop **and wipe** all data; the next `start` gives an
  empty database (re-run `alembic upgrade head` to re-apply migrations).
- `./scripts/dev-db.sh status` / `logs` / `url` — inspect and print the connection URL.

Port 5433 is the default because 5432 is commonly occupied by a system PostgreSQL.
For a cloud database, set `DATABASE_URL` to the cloud DSN and skip the helper
entirely; nothing in the app requires the local container.

Health endpoints: `GET http://localhost:8000/health/live` and
`GET http://localhost:8000/health/ready` (readiness only reports whether a local
`DATABASE_URL` is configured; it does not probe any external target database).

Verify the scaffold locally:

```bash
uv run ruff check apps/api apps/mcp packages/python
uv run ruff format --check apps/api apps/mcp packages/python
uv run mypy apps/api/src apps/mcp/src packages/python/src
uv run pytest -q
cd apps/web && npm run lint && npm run typecheck && npm run test -- --run && npm run build
```

## CI enforcement checks

The following deterministic, stdlib-only checks run in CI (see `.github/workflows/ci.yml`);
they make no database, network, or model call:

- `uv run python scripts/ci/check_migrations.py` — static policy checks for `db/migrations/*.sql`.
- `uv run python scripts/ci/check_no_production_write_tools.py` — scans source for forbidden production-write capabilities.
- `uv run python scripts/ci/check_docs.py` — documentation consistency checks.

Development for this repository happens on the `001-schema-migration-guardian` feature branch.

## Core Problem & Target Users

Database schema changes can introduce production incidents even when the migration appears syntactically correct.

Examples include:
- Dropping a column still referenced by older application services.
- Adding indexes without considering table size and write activity.
- Executing DDL that requires disruptive table locks.
- Changing constraints that break existing application queries.
- Introducing query-plan regressions through schema or index modifications.

Traditional SQL linters and migration checks cannot independently establish the complete runtime impact of a migration across database activity, application code, and operational documentation.

**Target users:**
- Backend engineers
- Database administrators (DBAs)
- Platform engineering teams
- Site Reliability Engineers (SREs)
- Engineering teams operating PostgreSQL-backed applications

## Main User Workflow

1. The developer connects a repository or uploads a PostgreSQL migration file.
2. The developer selects the target database environment for read-only inspection.
3. The developer starts a migration analysis.
4. SchemaDrift analyzes the migration and presents affected database objects.
5. The developer reviews detected hazards, affected queries, and supporting evidence.
6. SchemaDrift proposes safer alternatives where necessary.
7. The developer reviews sandbox validation results and the generated migration plan.
8. The developer approves or rejects the proposal.
9. If approved, SchemaDrift creates a draft GitHub PR or adds a review comment. It never executes production DDL.

## Agent Workflow

SchemaDrift operates through a Plan → Act → Reflect → Report loop.

**Phase 1 — Plan**
- Parse the proposed SQL migration.
- Identify affected tables, columns, indexes, and constraints.
- Determine which database statistics, repository files, and documentation need inspection.
- Generate a structured inspection plan.

**Phase 2 — Act**
- Inspect PostgreSQL catalogs and available database statistics.
- Retrieve historical query patterns through `pg_stat_statements`, when available.
- Inspect current database activity through `pg_stat_activity`.
- Search application repositories for affected SQL statements, ORM models, and schema references.
- Retrieve relevant migration documentation and operational runbooks.

**Phase 3 — Reflect**
- Cross-reference database telemetry with application code.
- Identify potentially breaking changes and operational risks.
- Detect missing evidence and unavailable telemetry.
- Generate an expand-contract migration alternative when appropriate.
- Validate the alternative in an isolated PostgreSQL sandbox.
- Compare sandbox execution plans using `EXPLAIN (FORMAT JSON)`.

**Phase 4 — Report**
- Generate an evidence-backed risk assessment.
- List affected tables, queries, and application references.
- Display potential lock and performance risks.
- Show the proposed migration and rollback strategy.
- Present validation results, confidence, and unresolved uncertainties.
- Request human approval before creating a draft PR or review comment.

## Tools & Integrations

| Tool | Purpose |
|---|---|
| PostgreSQL Catalog Inspector | Read-only schema, table, index, and constraint inspection |
| PostgreSQL Statistics Inspector | Query statistics and current activity inspection |
| Repository Search | Search SQL files, ORM models, and application references |
| Documentation Retrieval | Retrieve migration playbooks and operational runbooks |
| Sandbox EXPLAIN Runner | Validate query plans in an isolated PostgreSQL environment |
| Migration Plan Generator | Generate expand-contract migration proposals |
| GitHub Integration | Create draft PRs and migration review comments |

## Technology Stack

**Frontend**
- Next.js
- React
- TypeScript
- Tailwind CSS
- Interactive SQL diff viewer
- Migration risk dashboard
- Query blast-radius visualization
- Human approval interface

**Backend and Agent**
- Python
- FastAPI
- LangGraph or Pydantic AI
- PostgreSQL for application state and agent checkpoints

**Retrieval**
- pgvector
- Hybrid keyword and semantic search
- SQL, ORM, and Markdown document indexing
- Reranking and source citation verification

**Infrastructure and Security**
- Custom Database Inspection and Sandbox MCP Server
- Docker-based ephemeral PostgreSQL sandbox
- Separate production read-only and sandbox database credentials
- SQL AST parsing and statement allowlisting
- Strict network and database permission boundaries
- Human-in-the-loop approval

**Observability and Evaluation**
- OpenTelemetry
- Langfuse
- Migration hazard benchmark suite
- Agent execution traces
- Cost, latency, and evaluation metrics

## Workflow Visualization
``` mermaid
flowchart TD
    A["Developer submits SQL migration"] --> B["Parse SQL migration"]
    B --> C["Identify affected database objects"]
    C --> D["Agent creates inspection plan"]

    D --> E["Inspect PostgreSQL catalogs"]
    D --> F["Inspect query statistics"]
    D --> G["Search application repository"]
    D --> H["Retrieve migration documentation"]

    E --> I["Correlate collected evidence"]
    F --> I
    G --> I
    H --> I

    I --> J{"Breaking changes or operational risks?"}

    J -->|No detected risks| K["Generate migration assessment"]
    J -->|Risks detected| L["Generate safer migration proposal"]

    L --> M["Run sandbox validation"]
    M --> N["Compare EXPLAIN plans and validation results"]
    N --> O["Reflect and revise proposal"]
    O --> K

    K --> P["Present evidence and risk report"]
    P --> Q{"Human approval"}
    Q -->|Reject| R["Close or revise proposal"]
    Q -->|Approve| S["Create draft GitHub PR/comment"]
    S --> T["Developer performs final review and deployment"]
```
## Critical Constraints

1. Production database access must remain strictly read-only.
2. All experimental SQL execution must occur in an isolated sandbox.
3. The agent must never autonomously execute production DDL.
4. SQL AST validation must be supplemented by database permissions and infrastructure isolation.
5. Every detected hazard must have supporting evidence or be explicitly marked as an unverified risk.
6. Missing telemetry must not be represented as proof of safety.
7. Human approval is mandatory before any GitHub PR or review comment is created.
8. Sandbox results must disclose differences between the test environment and production.

## Key design constraints

- Deterministic parsing/risk rules; LLM for bounded planning and explanation only.
- Production inspection is read-only and uses fixed query templates.
- Candidate DDL is executed only in a disposable network-isolated sandbox after user approval.
- MVP uses plain `EXPLAIN (FORMAT JSON)`, never `EXPLAIN ANALYZE`.
- Tenant isolation is enforced by application authorization, composite foreign keys, RLS and tenant-scoped checkpoints.
- GitHub draft PR is a Tier-3 action requiring durable LangGraph interrupt approval.
- Vector search is deferred until a retrieval benchmark proves it is necessary.

## Documentation

- `docs/constitution.md` — rules and architecture principles.
- `AGENTS.md` — coding-agent startup, quality gates and escalation rules.
- `docs/spec.md` — MVP feature specification and acceptance criteria.
- `docs/architecture.md` — system boundaries, data model, RLS, MCP and graph state.
- `docs/security.md` — threat model, tenant isolation and action controls.
- `docs/evaluation.md` — benchmark data, metrics and CI release gates.
- `docs/plan.md` — phased implementation and verification gates.
- `docs/portfolio.md` — interview/demo positioning and honest limitations.
