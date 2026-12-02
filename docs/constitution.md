# SchemaDrift Constitution

**Status:** Proposed baseline for the greenfield repository  
**Version:** 1.0.0  
**Last reviewed:** 2026-12-01  
**Authority:** This document is the project-level engineering contract. `AGENTS.md` is an execution guide; feature specifications may add constraints but may not weaken this constitution.

## 1. Mission and product boundary

SchemaDrift is a PostgreSQL migration-risk analysis and review assistant. It parses a proposed migration, inspects an explicitly configured database through read-only interfaces, correlates schema and query evidence with a pinned source-repository snapshot, tests approved proposals in a disposable sandbox, and produces a human-reviewable risk report and migration plan.

SchemaDrift is **not**:

- A production migration runner or database administration console.
- A general-purpose SQL editor, shell, code execution environment, or autonomous DBA.
- A guarantee that a migration is safe merely because no dependency was found.
- A replacement for staging, load tests, backups, on-call review, or an organization's release process.
- A system that silently copies raw production data into its own database, model provider, vector store, or sandbox.

Every material finding must be grounded in one or more typed evidence records. Every claim must disclose its evidence source, collection time, database version, source commit, and limitations. Lack of evidence is `UNKNOWN`, never `SAFE`.

## 2. Domain correctness

The user is a backend engineer, DBA, SRE, or platform engineer deciding whether a proposed PostgreSQL migration is compatible and operationally acceptable.

Correctness means:

1. Every migration is parsed with a PostgreSQL-version-aware parser. Unsupported or ambiguous syntax produces an explicit `PARSER_UNSUPPORTED` or `ANALYSIS_INCOMPLETE` result; it is not silently skipped.
2. Database inspection runs through allowlisted, parameterized query templates using credentials that cannot write, own objects, bypass RLS, or execute arbitrary SQL.
3. Historical query statistics, current activity, repository references, and catalog metadata are labelled by source and observation window. `pg_stat_activity` is a point-in-time view; it is not described as historical telemetry.
4. A missing query, code reference, statistic, or telemetry extension never proves that an object is unused.
5. Lock-risk assessments use PostgreSQL-version-aware operation and lock semantics. They do not invent a precise duration from estimated table size or LLM reasoning.
6. Production inspection uses `EXPLAIN (FORMAT JSON)` without `ANALYZE`. `EXPLAIN ANALYZE` executes the statement and is forbidden in production and in the MVP sandbox workflow.
7. Any sandbox test is disposable, isolated, resource-capped, and based on synthetic or explicitly sanitized data. Sandbox results disclose environment mismatch.
8. Destructive, irreversible, and data-loss operations include an explicit reversibility classification. The system must not imply that a dropped column can be restored by inverse DDL.
9. The agent may recommend; it may not deploy, execute production DDL, or change production state.

## 3. Architecture principles

Use a **modular monolith with ports-and-adapters (hexagonal architecture)**. Keep domain rules independent from FastAPI, LangGraph, PostgreSQL drivers, MCP, LLM vendors, GitHub, and the frontend. Deploy the API, MCP tool process, and sandbox runner as separate processes/containers from one repository so security boundaries are real without prematurely creating a distributed microservice estate.

Required principles:

- SOLID: one reason to change per module; depend on abstractions at domain boundaries; interface segregation for tool capabilities; substitution-compatible adapters; explicit composition at the application layer.
- Clean Architecture: `domain` has no framework imports; `application` orchestrates use cases; `ports` define contracts; `adapters` implement external systems; `interfaces` expose HTTP/MCP/UI.
- Composition over inheritance. Prefer small pure functions for deterministic analysis rules.
- Separate deterministic facts from model-generated interpretation. Parser, rule engine, risk classification, evidence scoring, authorization, SQL construction, and approval state are deterministic code.
- Use immutable analysis snapshots and append-only evidence/findings where possible. Re-analysis creates a new run; it does not mutate historical evidence.
- Use asynchronous I/O for network/database operations, bounded concurrency, explicit timeouts, and cancellation-safe cleanup.
- No event bus, microservice mesh, vector database, or generalized workflow framework without a measurable requirement and an ADR.

## 4. Technology baseline

These are the initial compatibility targets audited on 2026-12-01. Exact patch versions are committed in lockfiles and container image digests; do not use floating `latest` tags.

| Component | Baseline | Policy |
|---|---:|---|
| Python | 3.13.17 | Use `uv`; pin interpreter in `.python-version`. 3.15 is not selected despite being newer because a mature dependency matrix is more important than the newest interpreter for the first release. |
| FastAPI | 0.163.1 | Pin in `uv.lock`; Pydantic v2 models at API boundaries. |
| Pydantic | 2.14.4 | Strict input/output models; reject unknown fields for security-sensitive tool inputs. |
| LangGraph | 1.2.24 | Use Graph API and PostgreSQL-backed checkpoints; do not add a second agent framework. |
| MCP Python SDK | 2.3.0 | HTTP transport only when remote; bind tools to server-side authorization. |
| Psycopg | 3.3.9 | Use parameterized values and `psycopg.sql.Identifier` for identifiers. |
| Node.js | 24 LTS | Pin via `.nvmrc` / Volta and CI. Do not use Current/odd-numbered releases in production. |
| Next.js | 16.4.6 | App Router; server-side session handling; no database credentials in browser bundles. |
| React / React DOM | 19.3.1 | Pin both to the same exact patch; verify peer compatibility in the committed lockfile. |
| PostgreSQL application DB | 18.7 | Baseline supported major; include PostgreSQL 19 compatibility smoke tests before claiming support. |
| PostgreSQL sandbox | 18.7 | Match the inspected target major/minor where possible; otherwise report mismatch. |
| Vector search | Deferred | Do not install pgvector in MVP. Use PostgreSQL full-text/BM25 and exact symbol index first. Revisit only if evaluation proves a semantic-retrieval gap. |
| Spec Kit | 1.4.5 | Pin CLI installation; use its currently installed command/skill names. |

The dependency lock is authoritative. A newer patch may be adopted only through a dependency-update change with CI, vulnerability review, and updated compatibility notes. Never invent support based on a package's latest release alone.

## 5. Repository conventions

The repository must follow the layout in `docs/architecture.md`. Domain code may not import FastAPI, LangGraph, MCP SDK, SQLAlchemy/Psycopg, Next.js, or vendor SDKs. Cross-layer imports are checked by lint/architecture tests. Shared TypeScript and Python contracts are generated from versioned JSON Schema/OpenAPI contracts; do not hand-maintain duplicate shapes without contract tests.

Naming:

- Python: `snake_case`; classes `PascalCase`; constants `UPPER_SNAKE_CASE`.
- TypeScript: `camelCase`; components/types `PascalCase`.
- Database: `snake_case`; schema-qualified names; migrations are immutable once applied to any shared environment.
- IDs: UUIDv7 where supported by the application, otherwise UUIDv4. Do not expose sequential IDs.
- Time: UTC `timestamptz`; serialize RFC 3339 UTC values.
- Monetary/cost values: integer micro-USD or `numeric`, never binary float.

## 6. Secure data and tool policy

### 6.1 Data classification

- Public: public documentation and synthetic demo fixtures.
- Tenant-confidential: source code, schema metadata, query fingerprints, migration diffs, and findings.
- Secret: DSNs, OAuth credentials, access tokens, encryption keys, and provider API keys.

Secrets never enter prompts, logs, trace attributes, source control, or user-visible evidence. Raw SQL literals are redacted where practical before persistence or LLM submission. Tenant-confidential snippets are sent to an external model only under the tenant's explicit provider/data-processing configuration; otherwise the analysis uses deterministic rules and reports the model step unavailable.

### 6.2 Database boundary

Production DB credentials are read-only and cannot be database owner, superuser, `BYPASSRLS`, or members of a role that can write. The inspector exposes fixed catalog/statistics query templates, not an arbitrary SQL endpoint. It must not accept an LLM-generated SQL string. `default_transaction_read_only=on` is defense-in-depth, not the security boundary. Network egress is restricted to registered database endpoints. No production mutation tool is implemented.

The application database uses RLS on every tenant-owned table, tenant-filtered repositories, composite tenant foreign keys, and a non-owner runtime role. RLS is defense-in-depth; application authorization is mandatory on every request and tool call.

### 6.3 Tiered autonomy

| Tier | Allowed action | Rule |
|---|---|---|
| Tier 0 — Protected | Constitution, approval-gate implementation, security policy, golden evaluation fixtures, release workflow, and migration history | Agent must never modify these without explicit human confirmation and a recorded ADR. Tier 0 is a protected-artifact classification, not an execution capability. |
| Tier 1 — Auto-execute | Static parsing, catalog reads, bounded telemetry reads, repository/runbook search, and retrieval | Read-only, bounded, tenant-authorized, timeout-limited, and auditable. The agent cannot use Tier 1 tools to mutate external or tenant data. |
| Tier 2 — User approval | Provisioning a disposable sandbox, applying a candidate migration to that sandbox, or another additional non-production side effect initiated by the agent | Require an explicit user action before the tool runs. Display resource/time caps, data source, exact operation and expected cost. Sandbox destruction is automatic and logged. |
| Tier 3 — Approval + elevated permission | Creating a GitHub draft PR (the only MVP GitHub write), sending an external communication, incurring material/unbounded cost, or (in a system that permits it) writing to a production system | The LangGraph must call `interrupt()` before the action, persist the proposal, and wait for an authenticated human decision. Resume only after re-authorizing the user and revalidating the exact action payload. In SchemaDrift, production database writes/DDL remain prohibited even with approval. |

**Routine application persistence** (creating the analysis requested by the user, storing its report/checkpoint, and writing audit events) is part of the authenticated application workflow, not an autonomous Tier-1 tool capability or a separate Tier-2 side effect. It is performed only through tenant-scoped service/repository boundaries with idempotency and audit controls.

**Production DDL, production data writes, role/permission changes, and production migration execution are prohibited, not merely approval-gated.** There is no tool implementation, permission scope, credential, or UI control for them.

No LLM output can create or elevate a permission. Approval is bound to a canonical action hash, tenant, actor, resource, repository/branch, expiry, and idempotency key. Any payload change invalidates approval.

## 7. Agent behavior and evidence contract

The model is a planner and explanation synthesizer, not an authority on database facts.

- Every tool has a strict Pydantic input and output schema, an authorization policy, an explicit tier, timeout, retry policy, and tests.
- Tool outputs are untrusted data. Validate structure, size, tenant, source identity, and provenance before adding them to graph state.
- Use fixed tool names and pinned descriptions; the model may choose only from an allowlist attached to the current analysis.
- Maximum 3 attempts per idempotent Tier 1 tool call (initial + 2 retries) with exponential backoff and jitter; do not retry validation, authorization, unsupported syntax, or policy failures.
- Maximum 2 reflection cycles and 8 tool calls per analysis by default; all limits are configurable downward, not upward, without human approval.
- Do not recursively delegate agents or create autonomous sub-agents in MVP.
- State is scoped to one analysis thread. No cross-tenant or cross-analysis conversational memory. Long-term reusable data is versioned repository/runbook indexing, not model memory.
- Every finding has a stable rule ID, severity, confidence, status (`confirmed`, `likely`, `unknown`, `not_applicable`), evidence references, and remediation caveats.
- If evidence conflicts, the report shows the conflict; the agent must not choose one source silently.

## 8. Quality gates and definition of done

A task is complete only when all applicable items pass:

1. Acceptance criteria from the active Spec Kit feature are met.
2. Unit tests cover domain rules, boundary conditions, and negative cases.
3. Adapter contract/integration tests cover PostgreSQL, MCP, GitHub, or model boundaries touched by the change.
4. Tenant isolation tests prove Tenant A cannot read, update, resume, or retrieve Tenant B's resources using API, repository, MCP, cache, and checkpoint paths.
5. Security tests prove no production write tool exists and attempted production DDL is rejected before it reaches a database connection.
6. Evaluation fixtures are updated when a new migration hazard, rule, or tool is added. Golden fixture changes require an ADR and reviewer approval.
7. `ruff`, type checking, `pytest`, frontend lint/typecheck/build, dependency/security scan, migration checks, and smoke evaluation pass.
8. API/tool schemas and docs reflect the implementation. Observability contains no credentials or raw secrets.
9. Performance budgets and timeouts are tested, not only documented.
10. A human-reviewed diff confirms no unrelated files, policy relaxation, generated lockfile drift, or speculative dependency was introduced.

A test marked skipped/xfail cannot satisfy a required gate. The PR must state the reason and owner for any temporary exception.

## 9. Protected assets and escalation

Protected Tier-0 assets:

- `constitution.md`, `.specify/memory/constitution.md`, and `AGENTS.md` security/startup rules.
- `apps/api/src/schemadrift/security/approval*`, tenant authorization, database credential broker, and production read-only connector policies.
- `tests/security/`, `evals/golden/`, metric thresholds, and `scripts/ci/` enforcement.
- migration history already used by a shared environment.

An agent must stop and request human review before modifying a protected asset, adding a dependency, changing a public API/tool schema, changing an authorization scope, increasing cost/concurrency/retry budgets, enabling new data egress, changing model-provider retention configuration, or altering any security control. The human records an ADR with context, decision, risks, tests, and rollback plan.

## 10. Change control

Any change to product scope, autonomy tiers, supported PostgreSQL majors, data retention, deployment boundaries, or evaluation thresholds requires:

1. An updated feature spec or ADR.
2. A threat-model impact review.
3. New/updated automated tests and golden fixtures where applicable.
4. Explicit human approval.

The constitution can be amended only by a human after review; the coding agent may draft a proposed amendment but cannot commit it.
