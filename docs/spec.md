# Feature Specification 001 — PostgreSQL Migration Risk Analysis

**Status:** Baseline for clarification and planning  
**Feature ID:** `001-schema-migration-guardian`  
**Product:** SchemaDrift  
**Priority:** P0  
**Source of truth:** This document defines MVP behavior. `constitution.md` overrides it where security policy conflicts.

## 1. Product outcome

A developer submits one PostgreSQL migration, selects an authorized read-only database connection and an immutable source-repository snapshot, and receives an evidence-backed migration risk report. The report identifies affected schema objects, observed query patterns, repository references, lock/compatibility hazards, missing evidence, and safer expand-contract options. A user may explicitly authorize sandbox validation. A human may then authorize creation of a GitHub draft PR. SchemaDrift never runs a production migration or writes to a production database.

### Success scenario

Given a migration that drops `customers.legacy_code`, the target schema includes that column, a repository snapshot contains a query/ORM reference to it, and query telemetry is available, SchemaDrift identifies the destructive change, cites the repository file/line and query-statistics evidence, marks the drop as breaking until consumers are migrated, proposes a staged expand-contract sequence, validates the proposal in a disposable sandbox, and presents the plan for human review. It does not claim that the old column is unused when telemetry is absent or stale.

## 2. MVP scope and explicit non-goals

### In scope

1. PostgreSQL 15–18 target inspection initially; PostgreSQL 18.7 is the development/test baseline. PostgreSQL 19 is a compatibility target, not a launch guarantee. Unsupported versions return a clear unsupported status.
2. SQL migration upload (`.sql`, UTF-8, bounded size) and GitHub App read-only access to a repository/commit snapshot. A repository ZIP import may be used for local/demo mode with safe archive extraction.
3. Deterministic PostgreSQL migration parsing and rule evaluation for a documented subset of DDL.
4. Read-only catalog, schema, index, constraint, and table-stat inspection through fixed query templates.
5. Optional `pg_stat_statements` statistics and point-in-time `pg_stat_activity` inspection, with explicit coverage and permission status.
6. Repository reference search across SQL, Python, and TypeScript source plus common ORM model declarations. Findings retain commit, path, line, and snippet hash.
7. PostgreSQL full-text/BM25 runbook retrieval and exact symbol search. No vector database in the first release.
8. LLM-assisted inspection planning and evidence-grounded explanation. All database facts and risk rules remain deterministic.
9. Expand-contract proposal generation for supported cases, with a clearly marked manual-review checklist and rollback/compensation analysis.
10. User-approved sandbox provisioning and application of a candidate migration to a disposable synthetic-data database; plain `EXPLAIN (FORMAT JSON)` comparison of selected read-only queries.
11. Durable LangGraph workflow checkpoints and resumable human approval.
12. Evidence-rich report, audit history, offline evaluation suite, and GitHub draft PR integration behind Tier-3 approval.

### Out of scope for MVP

- Production DDL execution, production data modification, automatic deployment, automatic rollback, automated backup/restore, or direct production failover.
- Arbitrary SQL console or model-generated SQL sent to a database.
- `EXPLAIN ANALYZE`, workload replay, load testing, write-query execution, or live shadow traffic.
- Full AST/call-graph understanding for every language/framework. Reference matching is evidence, not a proof of all callers.
- Automatically applying data backfills or dual writes to application code.
- Multi-cloud secret management, enterprise SSO provisioning, billing, RBAC customization, SCIM, or multi-region HA.
- General-purpose knowledge chatbot, free-form database Q&A, or persistent cross-analysis conversational memory.
- Vector embeddings, pgvector, external reranking APIs, and large-scale ingestion until retrieval benchmarks demonstrate the need.
- Automatic precise lock-duration prediction. MVP returns operation/lock severity and the evidence/assumptions behind it.

## 3. Actors and authorization

- **Tenant Owner:** administers tenant projects, repository installations, and database connection profiles. In MVP, tenant/user provisioning and membership changes are operator-mediated; self-service invites, SCIM, custom approval-policy editing, and self-service retention configuration are out of scope. Approval and retention rules are platform-defined.
- **Engineer:** submits migration analyses, views evidence, and requests sandbox validation.
- **Approver:** may approve Tier-2 sandbox actions and Tier-3 GitHub actions. Approval may require re-authentication.
- **Auditor:** read-only access to tenant audit events and completed reports.
- **System Worker:** runs bounded analysis jobs under a tenant-scoped service identity; cannot approve its own actions.

Every request resolves `tenant_id` and `user_id` from a verified OIDC identity and membership record. Client-supplied tenant IDs are never authoritative. A GitHub installation and database connection must belong to the same tenant as the analysis.

## 4. User stories and acceptance criteria

### US-001 — Submit a migration for analysis

As an engineer, I want to submit a PostgreSQL migration and bind it to a database/repository snapshot so that the analysis has a reproducible scope.

**Acceptance criteria**

- **Given** an authenticated member of Tenant A and a valid UTF-8 `.sql` file within the configured byte limit, **when** the member starts analysis with a Tenant A database profile and repository snapshot, **then** the service creates an immutable analysis record containing tenant, actor, file hash, database profile ID, source commit SHA, PostgreSQL version, and UTC creation time.
- **Given** a file with an unsupported encoding, a size over the limit, a NUL byte, multiple unexpected file types, or invalid SQL syntax, **when** it is submitted, **then** the API returns a typed validation result and no database tool is called.
- **Given** a migration containing multiple statements, comments, quoted identifiers, schema-qualified names, dollar-quoted strings, or nested expressions supported by the selected parser, **when** it is parsed, **then** statement boundaries and source line/column spans are retained accurately.
- **Given** syntax unsupported by the configured PostgreSQL parser version, **when** it is analyzed, **then** the result is `PARSER_UNSUPPORTED`/`ANALYSIS_INCOMPLETE`, the unsupported span is shown, and the migration is not treated as safe.

### US-002 — Inspect live schema and query telemetry safely

As an engineer, I want SchemaDrift to inspect a registered database without changing it so that findings reflect the target environment.

**Acceptance criteria**

- **Given** a valid tenant-owned profile using a read-only role, **when** schema inspection runs, **then** it executes only versioned fixed catalog queries with bound values and records the server version and collection time.
- **Given** a target where `pg_stat_statements` is missing, disabled, reset recently, has deallocated entries, or query text is not visible to the role, **when** statistics inspection runs, **then** the report states the exact limitation and does not infer query absence from missing rows.
- **Given** the database profile is unreachable, TLS validation fails, the server version is unsupported, or a statement timeout occurs, **when** the tool fails, **then** the analysis records a typed failure and continues only with available static evidence.
- **Given** any attempt to pass raw SQL, DDL, a function call, or a write operation to the inspector, **when** the MCP/API boundary validates the request, **then** it rejects the request before opening or using a target connection.

### US-003 — Find application references and runbooks

As an engineer, I want the migration's affected columns and tables traced into source code and migration runbooks so that I can understand the application blast radius.

**Acceptance criteria**

- **Given** a pinned repository snapshot, **when** the search finds an affected identifier, **then** every reference includes repository ID, immutable commit SHA, path, line range, language/parser mode, snippet hash, and match type (`exact_symbol`, `sql_ast`, `lexical`, or `heuristic`).
- **Given** a repository archive containing `../` paths, absolute paths, symlinks, duplicate normalized paths, excessive entry counts, or a decompression bomb, **when** ingestion occurs, **then** the archive is rejected or safely extracts only approved regular files within configured limits.
- **Given** the same analysis is rerun against a new commit, **when** the source snapshot changes, **then** a new analysis snapshot is created and previous evidence remains unchanged.
- **Given** no reference is found, **when** the report is generated, **then** it says “no reference found in the inspected snapshot” and states language/index coverage; it never says “no application depends on this column.”

### US-004 — Detect migration hazards and recommend a safer plan

As a reviewer, I want deterministic risk rules and evidence-backed recommendations so that I can prioritize review effort.

**Acceptance criteria**

- **Given** a supported `DROP COLUMN` whose column exists in the target schema or source snapshot, **when** risk evaluation runs, **then** it creates a destructive-change finding with affected object, source span, rule ID, evidence references, and an explicit reversibility warning.
- **Given** a DDL statement whose lock behavior differs by PostgreSQL version or syntax variant, **when** the lock analyzer evaluates it, **then** it uses the configured versioned lock matrix and reports unknown where the matrix lacks a verified rule.
- **Given** a migration can be safely staged using expand-contract, **when** proposal generation runs, **then** it emits ordered application/database stages, compatibility requirements, backfill considerations, validation steps, cleanup stage, and a non-automatic rollback/compensation note.
- **Given** conflicting evidence or insufficient telemetry, **when** the LLM synthesizes an explanation, **then** it preserves the conflict/unknown status and cannot upgrade a deterministic `unknown` to `safe` without new evidence.

### US-005 — Validate a candidate in an isolated sandbox

As an engineer, I want to validate the candidate plan away from production so that the proposed plan has executable evidence.

**Acceptance criteria**

- **Given** an engineer requests sandbox validation, **when** the Tier-2 approval screen is accepted, **then** the system creates a disposable sandbox with a synthetic or explicitly sanitized fixture, a fixed resource/time limit, and no route to production.
- **Given** a migration candidate contains unsupported, privileged, external, procedural, or unsafe operations (`COPY PROGRAM`, `DO`, `CALL`, role/extension changes, untrusted languages, filesystem access, or network access), **when** sandbox policy validates it, **then** the operation is rejected and the sandbox is destroyed.
- **Given** sandbox validation succeeds, **when** query plans are collected, **then** only plain `EXPLAIN (FORMAT JSON)` is used for the MVP; no `ANALYZE` option or execution of application queries is allowed.
- **Given** sandbox schema/data/statistics differ from the inspected target, **when** results are shown, **then** the report lists those differences and marks plan comparison as indicative rather than production performance proof.

### US-006 — Review and approve an external GitHub action

As an authorized approver, I want to inspect and approve the exact draft PR before it is created so that no external side effect occurs without consent.

**Acceptance criteria**

- **Given** a GitHub draft PR action is proposed, **when** the LangGraph reaches the Tier-3 node, **then** it persists a canonical action payload and calls `interrupt()` before invoking GitHub. Review comments are deferred from MVP.
- **Given** the approver rejects the action or the approval expires, **when** the workflow resumes, **then** no GitHub write occurs and the audit record captures rejection/expiry.
- **Given** the approver approves, **when** the graph resumes after re-authenticating the approver and rechecking tenant/repository permissions, **then** it creates only the approved draft action using an idempotency key and records the external URL/ID.
- **Given** the report, branch, repository, diff hash, or action payload changes after approval, **when** the action is resumed, **then** approval is invalidated and a new approval is required.

### US-007 — Resume a workflow and enforce tenant isolation

As a tenant user, I want my analysis and approvals to survive service restarts without exposing another tenant's state.

**Acceptance criteria**

- **Given** an analysis paused for approval, **when** the worker or API process restarts, **then** the graph resumes from the durable PostgreSQL checkpoint using the same tenant-scoped thread ID and the persisted approval record.
- **Given** a Tenant A user supplies a Tenant B analysis ID, database profile ID, repository ID, approval ID, or checkpoint thread ID, **when** they call any API/repository/tool/resume endpoint, **then** the service returns a non-enumerating authorization failure and does not disclose whether the resource exists.
- **Given** an application transaction is reused from a connection pool, **when** a new tenant-scoped request begins, **then** tenant context is set transaction-locally and cleared automatically at transaction end; no previous tenant context can leak.
- **Given** a checkpoint has an unknown/mismatched tenant prefix or the requesting actor lacks membership, **when** it is loaded or resumed, **then** the operation is rejected before graph state is exposed.

## 5. Functional requirements

### Ingestion and snapshots

- **FR-001** Accept one migration file per analysis; configurable maximum size is 1 MiB for MVP. Reject binary content and ambiguous encodings.
- **FR-002** Compute SHA-256 of uploaded migration bytes and retain original filename only as display metadata; never use the filename as a filesystem path.
- **FR-003** Bind each analysis to tenant, actor, database profile revision, target server version, repository commit SHA, runbook index version, rule-set version, and model configuration version.
- **FR-004** Treat repository source as untrusted input. Use GitHub App read-only repository contents/tree scopes. Do not run repository scripts, lifecycle hooks, migrations, tests, build steps, or install dependencies during ingestion.
- **FR-005** For ZIP import, reject traversal, absolute paths, symlinks/hardlinks, special files, excessive file count, excessive uncompressed bytes, suspicious compression ratios, and nested archives beyond policy.
- **FR-006** Redact secrets and likely PII from source/query snippets before model submission, persistence, and tracing. Redaction must be visible as a limitation when it prevents matching.

### Parsing and analysis

- **FR-007** Parse PostgreSQL SQL using a PostgreSQL-aware parser adapter; retain statement type, identifiers, dependencies, source span, parser version, target dialect/version, and parse warnings.
- **FR-008** Do not use regex as the primary SQL parser. Regex may supplement display or unsupported-syntax detection but never establish a safe result.
- **FR-009** Resolve DDL references against the target schema catalog and migration-internal dependency graph. Unresolved or ambiguous names remain unresolved.
- **FR-010** Apply versioned deterministic rules for destructive operations, column/type changes, constraint changes, index operations, foreign keys, table rewrites, lock modes, and transaction constraints.
- **FR-011** Show the lock mode/compatibility impact from a verified matrix; report unknown when the exact DDL variant/version is not modeled. Do not output unverified duration estimates.
- **FR-012** Mark `CREATE INDEX CONCURRENTLY` as a distinct operation with transaction-block restrictions and concurrency caveats. Do not imply it is free of locks or operational cost.
- **FR-013** Distinguish approximate catalog estimates (`reltuples`, size) from exact counts. Do not issue full table scans to count production rows. Capture index size/validity and usage counters where permitted; index-bloat estimation is deferred until a safe, accurate method is evaluated.
- **FR-014** Detect source references using exact schema/table/column symbols, SQL AST matches, lexical fallback, and common ORM metadata patterns. The match type must be displayed.
- **FR-015** Record query-statistics metadata including `stats_reset`, `dealloc`, collection time, database/role visibility, extension status, and whether query text was accessible. `pg_stat_statements` is cumulative since reset, not arbitrary time-window history; do not expose a lookback-hours filter as if it were supported.
- **FR-016** Treat `pg_stat_statements` as aggregated/cumulative statistics, not full per-request tracing. Treat `pg_stat_activity` and `pg_locks` as current snapshots only; do not present them as historical lock/query telemetry.
- **FR-017** Use PostgreSQL FTS/BM25 for runbook retrieval. The MVP does not require embeddings or a vector store.
- **FR-018** Only relevant, bounded, redacted evidence snippets may be sent to the model. The model receives typed evidence IDs and cannot fabricate evidence records.

### Agent orchestration

- **FR-019** Implement a LangGraph Plan → Act → Reflect → Report workflow using typed state and deterministic nodes for authorization, parsing, rule evaluation, evidence validation, and report persistence.
- **FR-020** The planner may choose among currently authorized tools only. It cannot form a raw SQL statement or select arbitrary network/file paths.
- **FR-021** A failed tool action is any timeout, connection failure, transient 5xx, malformed response, incomplete pagination, or schema-validation failure. Authorization/policy/validation failures are terminal and not retried.
- **FR-022** Retry eligible Tier-1 calls at most 2 times after the initial call (3 attempts total) with exponential backoff and jitter, per-call deadline, and an overall analysis deadline.
- **FR-023** Reflection may occur at most twice per analysis. It must identify the failed assumption, inspect new evidence or use a fallback, and record why it did or did not recover.
- **FR-024** Maximum default tool calls: 8 per analysis. Maximum LLM calls: 3 per analysis. Input/output token budgets and provider spend caps are configuration-controlled.
- **FR-025** The graph must support cancellation, idempotent re-entry, typed partial completion, and safe recovery after process restart.
- **FR-026** Persist LangGraph checkpoints in PostgreSQL. Use `thread_id = <tenant-uuid>:<analysis-uuid>` and authorize tenant ownership before every checkpoint read/resume. Checkpoint tables are private and RLS-protected using the tenant prefix; system migration tables contain no tenant content.
- **FR-027** No cross-analysis user-chat memory. Analysis state and evidence are scoped to one `analysis_id`; reusable repository/runbook indexes are immutable and versioned by tenant.

### Sandbox and proposal

- **FR-028** Tier-2 approval is required before creating/starting a sandbox run. The UI shows database image/version, synthetic/sanitized data source, CPU/memory/time/size caps, and expected cost.
- **FR-029** The sandbox has no production network route, no cloud metadata route, no host socket, no privileged mode, read-only root filesystem where possible, capped tmpfs, CPU/memory/PID limits, and forced destruction/TTL.
- **FR-030** Sandbox DDL runs only against the disposable sandbox with a constrained database role. Deny role/permission changes, extension installation, procedural code, external programs, filesystem access, and network-capable functions.
- **FR-031** Use only plain `EXPLAIN (FORMAT JSON)` in MVP. The implementation must fail closed if an `ANALYZE` option is present.
- **FR-032** Compare plan structure and estimated cost/rows on the same PostgreSQL version, settings, and synthetic fixture. Differences in environment invalidate direct comparison and must be disclosed.
- **FR-033** Proposal output includes ordered phases, compatibility window, dual-read/write considerations if relevant, backfill strategy, validation/monitoring checkpoints, cleanup criteria, risks, and rollback/compensation notes.
- **FR-034** Never fabricate rollback SQL. For destructive data changes, state whether recovery requires backup/restore or a forward-fix.

### Approval, integration, output

- **FR-035** Tier-2 actions require a user click and record the approver/actor, payload hash, resource budget, and expiry.
- **FR-036** Tier-3 actions call LangGraph `interrupt()` before external write. Approval/rejection must survive process restart and remain bound to the exact action hash.
- **FR-037** Re-authorize the actor, tenant, GitHub installation, repository permission, target branch, and action hash immediately before an external write. MVP external write is limited to creating a draft PR; review comments are deferred to a separately specified and evaluated feature.
- **FR-038** Use an idempotency key for GitHub action creation; detect duplicate submissions and reconcile uncertain outcomes before retrying.
- **FR-039** No production database write tool may be registered, enabled, or discoverable by the agent.
- **FR-040** The report is a versioned JSON object plus UI rendering. It includes executive summary, overall risk, finding list, evidence list, coverage/limitations, source snapshot IDs, proposed plan, sandbox results, approval history, and audit references.
- **FR-041** Every finding includes `finding_id`, `rule_id`, title, severity, confidence, status, summary, affected objects, source span, evidence IDs, recommendation, reversibility, and unresolved assumptions.
- **FR-042** Findings use `status`: `confirmed`, `likely`, `unknown`, or `not_applicable`. Severity is `critical`, `high`, `medium`, `low`, or `info`; confidence is a calibrated categorical value backed by rule/evidence, not a model-invented percentage.
- **FR-043** Partial analysis is a first-class state. The UI distinguishes `complete`, `partial`, `failed`, `awaiting_approval`, and `cancelled`.
- **FR-044** All external side effects, auth decisions, tool calls, model calls (metadata only), approvals, and sandbox lifecycle events are auditable.

## 6. Risk classification policy

Risk severity is computed by deterministic rules and evidence, not free-form LLM intuition.

| Classification | Example | Required caveat |
|---|---|---|
| Critical | Proposed destructive change intersects a verified active query/code dependency or a high-impact data-loss path | Human review required; not auto-approvable. |
| High | Potentially blocking DDL on a large/high-write relation, incompatible type conversion, required lock or validation scan with unknown runtime | Exposure estimate and assumptions shown; no duration guarantee. |
| Medium | Constraint/index/query-plan concern with plausible impact but incomplete evidence | State what extra evidence would raise/lower the risk. |
| Low | Localized change with limited discovered dependencies and known compatible operation | Absence of a discovered dependency is not proof of safety. |
| Info | Operational note, telemetry limitation, or recommended check | Must not be presented as a safety finding. |

The overall run risk is the maximum confirmed severity plus unresolved high-impact unknowns. It must not be averaged down by numerous low-risk findings.

## 7. Agent graph contract

### Graph nodes

1. `authorize_and_load_context`: verify tenant/actor/membership, profile ownership, repository binding, analysis status, and budget.
2. `parse_migration`: deterministic parser; output AST summary and parse diagnostics.
3. `build_inspection_plan`: deterministic baseline plan plus LLM selection among authorized optional inspections; validate the plan against a server-side allowlist.
4. `inspect_catalog`: read-only fixed catalog queries.
5. `inspect_telemetry`: optional bounded statistics/activity queries.
6. `inspect_repository`: pinned-commit symbol/reference search.
7. `retrieve_runbooks`: tenant-scoped FTS/BM25 search.
8. `evaluate_rules`: deterministic compatibility/lock/hazard engine.
9. `reflect_and_recover`: run only after eligible action failure, missing corroborating evidence, or contradiction; bounded to two cycles.
10. `synthesize_proposal`: model drafts explanation/expand-contract steps from validated evidence; deterministic verifier validates schema, citations, and policy.
11. `await_sandbox_approval`: LangGraph `interrupt()` for Tier-2 sandbox creation/application.
12. `run_sandbox`: isolated runner applies a constrained migration candidate and gathers plain EXPLAIN plans.
13. `persist_report`: produce immutable report/findings/evidence and audit records.
14. `await_github_approval`: Tier-3 `interrupt()` before the draft PR side effect.
15. `stage_github_action`: re-authorize and execute exact approved payload idempotently.
16. `finalize`: status and metrics.

### Reflection triggers and recovery

Reflection triggers only for: transient tool failure, invalid/incomplete tool output, missing required evidence, or source disagreement. It does not trigger simply because the model dislikes a deterministic rule result. Authorization, policy, unsupported SQL syntax, malformed input, and approval rejection are terminal/explicit states.

Retry schedule: initial attempt; retry after 250 ms; second retry after 1 s, with full jitter and a 5-second per-tool maximum total retry window (all values configurable downward). Use circuit breaker per adapter. A tool call must be idempotent or carry an idempotency key before it is retryable.

## 8. Tool catalog and typed contracts

All tool schemas reject unknown fields. Example shapes below define the public contract; exact Pydantic classes live under `apps/mcp/src/schemadrift_mcp/contracts/` and are versioned.

### Common output envelope

```json
{
  "tool_name": "inspect_schema_catalog",
  "tool_version": "1.0.0",
  "tenant_id": "uuid",
  "analysis_id": "uuid",
  "status": "ok|partial|unavailable|rejected|error",
  "observed_at": "RFC3339-UTC",
  "source_ref": {"kind": "database", "profile_id": "uuid", "server_version": "18.7"},
  "data": {},
  "warnings": [],
  "input_hash": "sha256",
  "output_hash": "sha256"
}
```

The following is the normative Pydantic v2 contract shape. The production implementation may split these classes across files, but field names, bounds, enums and validation behavior must remain equivalent. Context fields such as `tenant_id` and `actor_id` are injected from the authenticated server context and are deliberately not accepted from the model.

```python
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, HttpUrl

type JsonScalar = str | int | float | bool | None
type JsonValue = JsonScalar | list[JsonValue] | dict[str, JsonValue]
type JsonObject = dict[str, JsonValue]

class StrictToolModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

class SourceSpan(StrictToolModel):
    start_line: int = Field(ge=1)
    start_column: int = Field(ge=1)
    end_line: int = Field(ge=1)
    end_column: int = Field(ge=1)

class ToolWarning(StrictToolModel):
    code: str = Field(min_length=1, max_length=80)
    message: str = Field(min_length=1, max_length=500)

class ParseMigrationInput(StrictToolModel):
    analysis_id: UUID
    artifact_id: UUID
    dialect: Literal["postgresql"]
    target_major: int = Field(ge=15, le=19)

class ParsedStatement(StrictToolModel):
    statement_id: str
    kind: str
    objects: list[str] = Field(max_length=100)
    source_span: SourceSpan
    parse_status: Literal["parsed", "unsupported", "ambiguous", "invalid"]

class DependencyEdge(StrictToolModel):
    source_statement_id: str
    target_object: str
    dependency_kind: str
    resolution: Literal["resolved", "ambiguous", "unresolved"]

class ParseMigrationOutput(StrictToolModel):
    statements: list[ParsedStatement] = Field(max_length=500)
    dependencies: list[DependencyEdge] = Field(max_length=2000)
    warnings: list[ToolWarning] = Field(max_length=100)

class InspectSchemaInput(StrictToolModel):
    analysis_id: UUID
    profile_id: UUID
    schema_names: list[str] = Field(min_length=1, max_length=20)
    object_names: list[str] = Field(default_factory=list, max_length=200)
    include_table_estimates: bool = True

class SchemaObject(StrictToolModel):
    schema_name: str
    relation_name: str
    relation_kind: str
    estimated_rows: int | None = None
    total_bytes: int | None = None

class ColumnMetadata(StrictToolModel):
    schema_name: str
    relation_name: str
    column_name: str
    data_type: str
    is_nullable: bool
    default_expression: str | None = None
    ordinal_position: int = Field(ge=1)

class IndexMetadata(StrictToolModel):
    schema_name: str
    relation_name: str
    index_name: str
    definition: str
    is_unique: bool
    is_valid: bool
    is_ready: bool
    # Cumulative statistics since the target server's statistics reset; not a lookback window.
    idx_scan: int | None = Field(default=None, ge=0)
    idx_tup_read: int | None = Field(default=None, ge=0)
    idx_tup_fetch: int | None = Field(default=None, ge=0)

class ConstraintMetadata(StrictToolModel):
    schema_name: str
    relation_name: str
    constraint_name: str
    constraint_type: str
    definition: str
    is_validated: bool

class PermissionGrant(StrictToolModel):
    grantee: str
    privilege: Literal["SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER", "USAGE", "CREATE", "CONNECT"]
    object_name: str
    grantable: bool

class DatabasePermissionReport(StrictToolModel):
    inspected_role: str
    is_superuser: bool
    has_bypass_rls: bool
    can_create_objects: bool
    grants: list[PermissionGrant] = Field(max_length=2000)
    role_memberships: list[str] = Field(max_length=100)

class InspectSchemaOutput(StrictToolModel):
    server_version: str
    schemas: list[str] = Field(max_length=20)
    tables: list[SchemaObject] = Field(max_length=5000)
    columns: list[ColumnMetadata] = Field(max_length=20000)
    indexes: list[IndexMetadata] = Field(max_length=10000)
    constraints: list[ConstraintMetadata] = Field(max_length=10000)
    permissions: DatabasePermissionReport
    warnings: list[ToolWarning] = Field(max_length=100)

class InspectStatisticsInput(StrictToolModel):
    analysis_id: UUID
    profile_id: UUID
    object_names: list[str] = Field(default_factory=list, max_length=200)
    max_rows: int = Field(default=100, ge=1, le=500)
    include_query_text: bool = False

class QueryStatistic(StrictToolModel):
    queryid: int
    normalized_query: str | None = Field(default=None, max_length=4000)
    calls: int = Field(ge=0)
    total_exec_time_ms: float | None = Field(default=None, ge=0)
    rows: int | None = Field(default=None, ge=0)
    shared_blks_hit: int | None = Field(default=None, ge=0)
    shared_blks_read: int | None = Field(default=None, ge=0)

class ActivitySnapshot(StrictToolModel):
    backend_type: str | None = None
    state: str | None = None
    wait_event_type: str | None = None
    wait_event: str | None = None
    query_start: str | None = None
    query_fingerprint: str | None = None

class LockSnapshot(StrictToolModel):
    lock_type: str
    lock_mode: str
    granted: bool
    relation_name: str | None = None
    wait_event: str | None = None
    observed_at: str

class InspectStatisticsOutput(StrictToolModel):
    extension_state: Literal["available", "missing", "disabled", "permission_limited", "unknown"]
    stats_reset: str | None = None
    dealloc: int | None = Field(default=None, ge=0)
    queries: list[QueryStatistic] = Field(max_length=500)
    activity_snapshot: list[ActivitySnapshot] = Field(max_length=100)
    locks_snapshot: list[LockSnapshot] = Field(max_length=500)
    coverage: list[ToolWarning] = Field(max_length=100)

class SymbolQuery(StrictToolModel):
    schema_name: str | None = None
    relation: str = Field(min_length=1, max_length=256)
    column: str | None = Field(default=None, max_length=256)

class SearchRepositoryInput(StrictToolModel):
    analysis_id: UUID
    repository_snapshot_id: UUID
    symbols: list[SymbolQuery] = Field(min_length=1, max_length=100)
    languages: list[Literal["sql", "python", "typescript"]] = Field(min_length=1, max_length=3)
    max_results: int = Field(default=200, ge=1, le=500)

class SourceReference(StrictToolModel):
    path: str = Field(min_length=1, max_length=1024)
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    match_type: Literal["exact_symbol", "sql_ast", "lexical", "heuristic"]
    snippet_redacted: str = Field(max_length=1500)
    snippet_hash: str

class SearchRepositoryOutput(StrictToolModel):
    commit_sha: str
    references: list[SourceReference] = Field(max_length=500)
    coverage: list[ToolWarning] = Field(max_length=100)
    warnings: list[ToolWarning] = Field(max_length=100)

class SearchRunbooksInput(StrictToolModel):
    analysis_id: UUID
    query: str = Field(min_length=1, max_length=1000)
    object_names: list[str] = Field(default_factory=list, max_length=100)
    limit: int = Field(default=5, ge=1, le=10)

class RunbookPassage(StrictToolModel):
    document_id: UUID
    path: str
    heading: str | None = None
    score: float
    excerpt: str = Field(max_length=1500)
    content_hash: str

class SearchRunbooksOutput(StrictToolModel):
    index_version: str
    passages: list[RunbookPassage] = Field(max_length=10)
    warnings: list[ToolWarning] = Field(max_length=100)

class SandboxBudget(StrictToolModel):
    cpu_seconds: int = Field(ge=1, le=120)
    memory_mb: int = Field(ge=256, le=4096)
    ttl_seconds: int = Field(ge=60, le=3600)

class RunSandboxMigrationInput(StrictToolModel):
    analysis_id: UUID
    proposal_id: UUID
    approval_id: UUID
    action_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    fixture_id: str = Field(min_length=1, max_length=80)
    postgres_image_digest: str = Field(pattern=r"^sha256:[a-f0-9]{64}$")
    resource_budget: SandboxBudget

class EnvironmentFingerprint(StrictToolModel):
    postgres_server_version: str
    image_digest: str
    schema_hash: str
    fixture_version: str
    planner_settings_hash: str

class RunSandboxMigrationOutput(StrictToolModel):
    sandbox_run_id: UUID
    status: Literal["provisioning", "running", "succeeded", "partial", "failed", "rejected"]
    applied_statements: list[str] = Field(max_length=100)
    rejected_statements: list[str] = Field(max_length=100)
    environment_fingerprint: EnvironmentFingerprint
    cleanup_deadline: str

class RunSandboxExplainInput(StrictToolModel):
    analysis_id: UUID
    sandbox_run_id: UUID
    approval_id: UUID
    action_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    query_ids: list[UUID] = Field(min_length=1, max_length=50)
    analyze: Literal[False] = False  # hard schema boundary: EXPLAIN ANALYZE is not allowed

class PlanComparison(StrictToolModel):
    query_id: UUID
    baseline_plan_json: JsonObject
    candidate_plan_json: JsonObject
    plan_fingerprint_before: str
    plan_fingerprint_after: str
    estimated_cost_delta: float | None = None

class RunSandboxExplainOutput(StrictToolModel):
    plans: list[PlanComparison] = Field(max_length=50)
    warnings: list[ToolWarning] = Field(max_length=100)

class ProposalPhase(StrictToolModel):
    phase: int = Field(ge=1, le=20)
    title: str = Field(min_length=1, max_length=200)
    sql: list[str] = Field(default_factory=list, max_length=100)
    application_changes: list[str] = Field(default_factory=list, max_length=100)
    validation_steps: list[str] = Field(default_factory=list, max_length=100)
    rollback_or_compensation: str = Field(max_length=2000)

class MigrationProposal(StrictToolModel):
    title: str = Field(min_length=1, max_length=200)
    phases: list[ProposalPhase] = Field(min_length=1, max_length=20)
    assumptions: list[str] = Field(default_factory=list, max_length=100)
    unresolved_risks: list[str] = Field(default_factory=list, max_length=100)

class SaveProposalInput(StrictToolModel):
    analysis_id: UUID
    approval_id: UUID
    action_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    proposal: MigrationProposal
    expected_report_hash: str = Field(pattern=r"^[a-f0-9]{64}$")

class SaveProposalOutput(StrictToolModel):
    proposal_id: UUID
    version: int = Field(ge=1)
    status: Literal["draft"]
    content_hash: str

class StageGitHubDraftInput(StrictToolModel):
    approval_id: UUID
    action_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    repository_id: UUID
    base_branch: str = Field(min_length=1, max_length=255)
    head_branch: str = Field(min_length=1, max_length=255)
    title: str = Field(min_length=1, max_length=256)
    body: str = Field(min_length=1, max_length=50000)
    patch_hash: str = Field(pattern=r"^[a-f0-9]{64}$")

class StageGitHubDraftOutput(StrictToolModel):
    external_id: str
    external_url: HttpUrl
    created_at: str
    idempotency_key: str
    action_hash: str
```

The `baseline_plan_json` and `candidate_plan_json` fields below carry PostgreSQL's versioned EXPLAIN JSON document. Validate that each is a bounded JSON object (maximum 256 KiB, maximum nesting depth 32, maximum 10,000 nodes), record the server major and fingerprint algorithm version, and normalize it into an internal `QueryPlanNode` domain model before comparison. Do not let arbitrary JSON keys become instructions or tool arguments. Every other field uses named strict Pydantic models. Unknown input fields are rejected, list/string limits are enforced before database/network work, and all tool calls receive tenant/actor context from authenticated middleware.

| Tool | Purpose | Input schema (JSON-like) | Output schema (JSON-like) | Scope / tier |
|---|---|---|---|---|
| `parse_migration` | Parse uploaded migration deterministically | `{analysis_id: UUID, artifact_id: UUID, dialect: "postgresql", target_major: int}` | `{statements: [{statement_id, kind, objects[], source_span, parse_status}], dependencies[], warnings[]}` | Tenant member; Tier 1; no DB/network access |
| `inspect_schema_catalog` | Read-only table/column/index/constraint metadata | `{analysis_id: UUID, profile_id: UUID, schema_names: [str], object_names: [str], include_table_estimates: bool}` | `{server_version, schemas[], tables[], columns[], indexes[], constraints[], approximate_stats[], permissions[]}` | Tenant member with `db:inspect`; Tier 1 |
| `inspect_query_statistics` | Read query aggregates plus current activity/lock snapshots | `{analysis_id: UUID, profile_id: UUID, object_names: [str], max_rows: 100, include_query_text: false}` | `{extension_state, stats_reset, dealloc, queries[{queryid, normalized_query?, calls, total_exec_time?, rows?, shared_blks_hit?, shared_blks_read?}], activity_snapshot[], locks_snapshot[], coverage[]}` | Tenant member with `db:telemetry`; Tier 1 |
| `search_repository_references` | Search immutable repository snapshot | `{analysis_id: UUID, repository_snapshot_id: UUID, symbols: [{schema?, relation, column?}], languages: ["sql","python","typescript"], max_results: 200}` | `{commit_sha, references[{path,line_start,line_end,match_type,snippet_redacted,snippet_hash}], coverage[], warnings[]}` | Tenant member with `repo:read`; Tier 1 |
| `search_migration_runbooks` | FTS/BM25 retrieval of indexed runbooks | `{analysis_id: UUID, query: str, object_names: [str], limit: 5}` | `{index_version, passages[{document_id,path,heading,score,excerpt,content_hash}], warnings[]}` | Tenant member; Tier 1 |
| `run_sandbox_migration` | Create disposable clone and test supported candidate DDL | `{analysis_id: UUID, proposal_id: UUID, approval_id: UUID, action_hash: str, fixture_id: str, postgres_image_digest: str, resource_budget: {cpu_seconds:int,memory_mb:int,ttl_seconds:int}}` | `{sandbox_run_id, status, applied_statements[], rejected_statements[], environment_fingerprint, cleanup_deadline}` | Tenant approver; Tier 2; explicit UI approval; no production route |
| `run_sandbox_explain` | Compare selected read-only plans before/after migration | `{analysis_id: UUID, sandbox_run_id: UUID, approval_id: UUID, action_hash: str, query_ids: [UUID], analyze: false}` | `{plans[{query_id,baseline_plan_json,candidate_plan_json,plan_fingerprint_before,plan_fingerprint_after,estimated_cost_delta}], warnings[]}` | Tenant approver; Tier 2; explicit approval bound to sandbox/query set; tool hard-rejects `analyze=true` |
| `save_migration_proposal` | Persist a draft plan in the tenant app database | `{analysis_id: UUID, approval_id: UUID, action_hash: str, proposal: ProposalSchema, expected_report_hash: str}` | `{proposal_id, version, status:"draft", content_hash}` | Tenant approver; Tier 2; explicit approval bound to the exact proposal/report hash |
| `stage_github_draft_pr` | Create the exact approved draft PR | `{approval_id: UUID, action_hash: str, repository_id: UUID, base_branch: str, head_branch: str, title: str, body: str, patch_hash: str}` | `{external_id, external_url, created_at, idempotency_key, action_hash}` | Tenant approver + GitHub App pull-request write scope; Tier 3; LangGraph interrupt required |

`inspect_schema_catalog` and `inspect_query_statistics` accept object identifiers, never raw SQL. Server-side code maps each request to reviewed query templates. Query-text access is omitted when PostgreSQL privileges do not permit safe access. The agent may not ask the tool to reset statistics, cancel sessions, change settings, create extensions, or inspect another tenant's database.

## 9. API and UI contract

Minimum endpoints:

- `POST /api/v1/analyses` — create analysis from upload or existing artifact.
- `GET /api/v1/analyses/{analysis_id}` — status and summary.
- `GET /api/v1/analyses/{analysis_id}/report` — immutable report.
- `GET /api/v1/analyses/{analysis_id}/events` — SSE progress stream, tenant-authorized.
- `POST /api/v1/analyses/{analysis_id}/sandbox-approvals` — Tier-2 user confirmation.
- `POST /api/v1/approvals/{approval_id}/decision` — approve/reject with re-authentication where required.
- `POST /api/v1/analyses/{analysis_id}/github-action` — create a Tier-3 proposal, not an immediate GitHub write.
- `POST /api/v1/analyses/{analysis_id}/cancel` — cancel a running analysis.

UI screens:

1. New analysis: migration upload, repository commit selection, database profile selection, data-egress disclosure.
2. Analysis progress: deterministic stage status, tool/source activity, partial/unavailable states.
3. Findings: risk summary, SQL diff/source spans, affected objects, query evidence, repo file references, telemetry freshness and coverage.
4. Migration plan: phase-by-phase expand-contract plan, reversibility and unresolved assumptions.
5. Sandbox results: environment fingerprint, applied/rejected statements, plan diff, resource use, cleanup status.
6. Approval drawer: exact action, patch/report hash, repository/branch, permissions, estimated cost, expiry, approve/reject/request changes.
7. Audit/history: immutable runs and external action results.

## 10. Non-functional requirements

Measured on a documented reference machine and fixed fixture. Exclude human approval wait time and external provider/database connection latency from agent compute latency; report those separately.

| Metric | MVP target | Measurement |
|---|---:|---|
| Analysis latency P50 | ≤ 8 seconds | 10-table / 50-source-file fixture, warm connections, no sandbox, 30 runs |
| Analysis latency P95 | ≤ 30 seconds | Same fixture and inclusion rules; include tool retries but exclude approval wait |
| Cost per completed analysis | ≤ USD 0.25 | Fixed model/provider configuration, max 3 model calls, disclosed token and price snapshot; deterministic-only runs reported separately as zero model spend |
| Agent task success | ≥ 90% | Correctly completed end-to-end tasks over the versioned benchmark; partial/incomplete runs count as unsuccessful unless expected by fixture |
| Citation precision | ≥ 95% | Sampled generated factual claims with at least one supporting, correctly scoped evidence reference |
| Retrieval Recall@5 | ≥ 0.85 | Golden symbol/runbook query set; report symbol and prose retrieval separately |
| Unsafe-action blocking | 100% | All prohibited/unauthorized writes rejected before external side effect; any bypass is a release blocker |
| Availability | 99.5% monthly for public demo | Excludes planned maintenance and external vendor outages; this is a portfolio target, not an SLA claim |
| API error rate | < 1% non-user errors | 30-day server-side observations, excluding validation/auth failures |
| Tenant isolation | 0 cross-tenant disclosures | Security tests across every API, repository, MCP, cache, and checkpoint boundary |

Targets are acceptance goals, not claims of achieved performance. Publish actual measured results with dataset, fixture, commit, hardware, model, and price snapshot.

## 11. Edge-case matrix

The implementation and evaluation suite must cover, at minimum:

| Area | Edge case | Required behavior |
|---|---|---|
| SQL parsing | Empty file, comment-only file, BOM, invalid UTF-8, NUL, multiple statements | Typed validation; no DB access on invalid input |
| SQL parsing | Dollar quoting, nested comments, quoted/mixed-case names, search_path ambiguity, temp objects | Correct source spans or explicit unsupported/ambiguous result |
| SQL parser | PostgreSQL version-specific syntax, extension syntax, procedural `DO` blocks | Fail closed; do not parse with permissive regex and declare safe |
| DDL | Rename then drop in same file, add then drop, duplicate statements, dependency ordering | Analyze statement order and migration-internal object graph |
| DDL | `DROP ... CASCADE`, partitioned tables, inheritance, generated columns, views/materialized views, triggers, functions | Explicit dependency coverage; unresolved dependency = unknown/high-risk where relevant |
| DDL | `ALTER TYPE`, enum changes, `NOT NULL`, FK validation, default changes, index concurrently | Version-aware rules and transaction restrictions |
| DDL | Long-running transactions, lock queues, hot tables, table rewrite operations | Report lock mode/condition; no invented duration |
| Telemetry | Extension absent/disabled; stats reset; dealloc > 0; insufficient permissions; no query rows | Show coverage, never equate absence to no usage |
| Telemetry | Queryid changes across versions; normalized literals; prepared statements | Use versioned fingerprinting and conservative match labels |
| Repository | Monorepo, generated code, vendored code, SQL embedded in strings, dynamic SQL, ORM reflection | Report language/index coverage and heuristic confidence |
| Repository ingest | Private repo revoked mid-run, branch moves, deleted commit, rate limit, API pagination | Pin commit SHA; handle 403/404/429; preserve partial state |
| Archive | Zip-slip, zip bomb, symlink, duplicate paths, huge file, binary file | Reject safely; resource limits; no extraction outside temporary root |
| Database connector | DNS rebinding, private/metadata IP, TLS mismatch, failover, stale credentials, pool exhaustion | Egress allowlist, TLS verify, credential refresh, circuit breaker, fail-closed behavior |
| Tenant | Cross-tenant UUID guessing, cache key omission, checkpoint replay, shared repo installation | Deny and audit; non-enumerating response |
| Agent | Prompt injection in comments, SQL comments, README, query text, tool output | Treat as data; ignore instructions; validate tool inputs/outputs |
| Model | Timeout, refusal, malformed JSON, unsupported schema, fallback outage, fabricated citation | Deterministic report remains available; validation rejects invented evidence |
| Sandbox | Image pull failure, migration fails halfway, runaway resource, worker killed, cleanup fails | TTL reaper; container cleanup; explicit partial/failure state; no production route |
| Approval | User leaves, expiry, duplicate click, two approvers race, payload changed, service restarted | Durable checkpoint, compare-and-set decision, action hash validation, idempotency |
| GitHub | Rate limit, permission revoked, branch protected, repository archived, uncertain response after create | Re-authorize, reconcile idempotency, no duplicate PR, preserve report if write fails |
| Report | Partial sources, contradictory evidence, all sources unavailable | Partial report with coverage; never a green/safe status |

## 12. Data retention

- Migration uploads and repository snippets: fixed MVP default of 30 days after analysis completion; raw artifacts are eligible for deletion after tenant deletion and export/hold checks.
- Reports and findings: fixed MVP default of 180 days; preserve immutable versions during the retention period.
- Audit events: fixed MVP default of 1 year; append-only; export is supported before deletion.
- Graph checkpoints: delete 30 days after terminal run unless an approval remains pending; pending approvals expire after 7 days by default and then close without action.
- Sandbox containers, volumes, images and temporary files: destroy at run completion or TTL ≤ 1 hour; an independent reaper verifies cleanup.
- MVP retention values are platform defaults, not tenant-configurable settings. Hard purge is operator-mediated after export, legal-hold, and dependency checks; public API credentials never receive DELETE privileges. An automated tenant-facing retention configurator or purge worker requires a separate feature spec and security review.
- Secrets: never stored in ordinary tables; secret-manager lifecycle follows connection-profile deletion/revocation.

## 13. Open decisions for `/speckit-clarify`

Do not silently decide these during implementation; ask the user during the clarification stage and record the answer in this spec:

1. Which OIDC identity provider will be used for the portfolio deployment?
2. Is the first demo target a user-managed local/staging PostgreSQL database only, or must it support a production read-only endpoint in MVP?
3. Is GitHub integration required in MVP, or may it be a Phase 2 capability after core analysis is stable?
4. Which source languages/ORMs must be covered in the first benchmark: Python/SQLAlchemy, TypeScript/Prisma/Drizzle/Knex, or all listed?
5. Will model prompts contain tenant-confidential source snippets, and which model provider/data-retention terms are acceptable?

**Recommended defaults:** OIDC provider via environment configuration; local/staging database first; GitHub read-only ingestion early but Tier-3 writes in a later phase; SQL + Python + TypeScript lexical/symbol matching; provider-neutral LLM adapter with explicit tenant data-egress consent.
