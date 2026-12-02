# Implementation Plan: PostgreSQL Migration Risk Analysis

**Branch**: `001-schema-migration-guardian` | **Date**: 2026-12-02 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/001-schema-migration-guardian/spec.md`

## Summary

SchemaDrift is a modular-monolith, ports-and-adapters web service that ingests one
PostgreSQL migration, binds it to a read-only target database profile and an
immutable repository snapshot, runs deterministic parsing and a versioned rule
engine, correlates typed evidence (catalog, telemetry, source references, runbooks),
optionally validates a candidate in a disposable sandbox, and emits an evidence-backed
risk report and expand-contract proposal. A LangGraph Plan/Act/Reflect/Report graph
orchestrates bounded tool calls; every database fact and risk rule is deterministic,
and the model only plans and explains. Tier-2 (sandbox) and Tier-3 (GitHub draft PR)
actions require durable, payload-bound human approval. The API, MCP tool server, and
sandbox runner deploy as separate processes/containers from one repository.

## Technical Context

**Language/Version**: Python 3.13.17 (backend/domain/MCP); TypeScript on Node.js 24 LTS (web)

**Primary Dependencies**: FastAPI 0.163.1, Pydantic 2.14.4, LangGraph 1.2.24, MCP Python SDK 2.3.0, Psycopg 3.3.9; Next.js 16.4.6, React/React DOM 19.3.1

**Storage**: PostgreSQL 18.7 (application + `agent_state` checkpoints, RLS); encrypted object storage (artifacts/source); target PostgreSQL 15–18 via read-only role

**Testing**: pytest (+pytest-benchmark), Ruff, mypy, Bandit, pip-audit; frontend lint/typecheck/test/build; gitleaks; deterministic smoke evaluation

**Target Platform**: Linux server, containerized (Docker Compose for local; separate services in deployment)

**Project Type**: web-service — modular monolith plus separate MCP process and sandbox runner

**Performance Goals**: P50 ≤ 8s and P95 ≤ 30s analysis latency on the reference fixture (approval wait excluded); ≤ USD 0.25 per analysis

**Constraints**: No production writes/DDL, no arbitrary SQL endpoint, no `EXPLAIN ANALYZE`, enforced tenant isolation (RLS + app authz), bounded retries/reflection/tool calls, deterministic core outside the LLM

**Scale/Scope**: MVP single-region public demo; 60–100 synthetic evaluation cases; operator-mediated tenant provisioning; 90-day default retention (downward-configurable)

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Gate | Status |
|---|---|---|
| I. Evidence-Grounded Correctness | Every finding cites typed evidence or is `unknown`; no `safe` from missing data | PASS |
| II. Clean Architecture & SOLID | `domain` has no framework imports; enforced by architecture tests | PASS |
| III. Composition & Design Patterns | Ports/adapters, repository+Unit-of-Work, strategy, rule engine, state machine, outbox; contracts generated | PASS |
| IV. Deterministic Core, Model as Synthesizer | Parser/rules/authz/SQL/evidence deterministic; model cannot create/upgrade evidence | PASS |
| V. Efficient Algorithms & Data Structures | Bounded graph traversal, composite hash keys, top-k retrieval, explicit caps | PASS |
| VI. Security & Least Privilege | Read-only target role, fixed query templates, no prod write tool, RLS, tiered autonomy | PASS |
| VII. Scalability & Bounded Concurrency | Separate processes, async I/O, bounded pools, downward-only limits | PASS |
| VIII. Test-First & Verifiable Quality Gates | Unit/boundary/negative/tenant/security/adapter/eval gates defined | PASS |

**Post-design re-check:** PASS (see `research.md` and `data-model.md`; no violations).

**Open reconciliation (not a gate failure):** the clarified 90-day default retention
for analyses/evidence/audit in `spec.md` differs from the per-class table in
`docs/security.md` §9 (reports 180d, audit 1y, source 30d). The spec value governs
this feature; `docs/security.md` must be reconciled via an ADR before release.

## Project Structure

### Documentation (this feature)

```text
specs/001-schema-migration-guardian/
├── plan.md              # This file
├── research.md          # Phase 0 output
├── data-model.md        # Phase 1 output
├── quickstart.md        # Phase 1 output
├── contracts/           # Phase 1 output
└── tasks.md             # Phase 2 output (created by /speckit.tasks)
```

### Source Code (repository root)

```text
apps/
├── web/                 # Next.js App Router: app/, components/, features/, lib/auth/, tests/
├── api/                 # FastAPI: api/, application/, agent/, infrastructure/, security/, main.py
├── mcp/                 # separate tool process: contracts/, tools/, auth/, registry/, server.py
└── sandbox-runner/      # privileged boundary: src/, tests/
packages/
├── python/src/schemadrift_core/   # domain/, application/ports/, analysis/{parser,rules,evidence}/, contracts/
├── python/src/schemadrift_eval/   # smoke/retrieval/scenarios/full evaluation harness
└── contracts/                     # generated JSON Schema/OpenAPI
db/{migrations,roles,query_templates,fixtures}/
evals/{golden,smoke,scenarios,reports}/
tests/{unit,integration,security,contract,architecture}/
scripts/ci/  infra/{docker,compose,deploy}/
```

**Structure Decision**: Modular monolith (Option: web application) with three
deployable processes from one repository. `apps/api` is the composition root;
`packages/python` holds framework-free domain and ports; `apps/mcp` and
`apps/sandbox-runner` are separate credential/network boundaries. Frontend calls only
the FastAPI public API.

## Complexity Tracking

No constitution violations; no complexity exceptions to justify.