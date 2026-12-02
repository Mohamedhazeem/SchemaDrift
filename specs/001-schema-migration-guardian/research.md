# Phase 0 Research: PostgreSQL Migration Risk Analysis

**Feature**: 001-schema-migration-guardian | **Date**: 2026-12-02

All Technical Context fields are resolved; no `NEEDS CLARIFICATION` remain. Each
decision below records the choice, rationale, and rejected alternatives.

## R1. Application shape — modular monolith, separate processes

- **Decision**: One repository, one deployable API, plus separate MCP tool process and
  sandbox runner containers.
- **Rationale**: Shared contracts reduce coordination cost; isolating MCP and sandbox
  gives them smaller credential and network surfaces without a microservice estate.
- **Alternatives**: Single process (rejected: too large a credential/network blast
  radius); microservices (rejected: premature distribution, no measured need).

## R2. Agent framework — LangGraph Graph API

- **Decision**: LangGraph 1.2.x Graph API with PostgreSQL checkpoints and
  `interrupt()`/resume.
- **Rationale**: Explicit bounded graph, durable state, and human-in-the-loop
  interrupts match the approval and recovery requirements.
- **Alternatives**: Pydantic AI / custom loop (rejected: no second agent framework in
  MVP; custom loop reinvents checkpointing and interrupts).

## R3. Database access — Psycopg 3 with fixed templates

- **Decision**: Direct parameterized SQL via reviewed query templates; identifier
  allowlisting with `psycopg.sql.Identifier`; ORM only for ordinary persistence if it
  materially helps.
- **Rationale**: Keeps inspection SQL visible and auditable; avoids hiding dynamic
  behavior behind an ORM.
- **Alternatives**: SQLAlchemy Core for inspection (rejected: obscures fixed templates);
  raw string SQL (rejected: injection risk).

## R4. Retrieval — FTS/BM25 + exact symbol index

- **Decision**: PostgreSQL full-text/BM25 for runbooks and a composite-key exact symbol
  index for source references; no vector store in MVP.
- **Rationale**: Exact symbol matching is the primary need; embeddings add cost,
  privacy, and failure surface without a proven gap.
- **Alternatives**: pgvector/embeddings (rejected: deferred until a retrieval benchmark
  shows a measurable gap; requires ADR).

## R5. Tenant isolation — RLS + application authorization + narrow resolver

- **Decision**: `ENABLE`/`FORCE` RLS on every tenant table, composite `(tenant_id, id)`
  foreign keys, transaction-local `set_config('app.tenant_id', …, true)`, and one
  `NOLOGIN`, non-`BYPASSRLS` membership-resolver `SECURITY DEFINER` function with
  SELECT on identity tables only.
- **Rationale**: RLS is defense-in-depth; application authorization is mandatory; the
  single bypass path is non-login, least-privilege, and independently testable.
- **Alternatives**: RLS-only (rejected: a compromised app role could set a custom GUC);
  per-tenant roles (rejected for MVP: operational overhead; noted as higher-assurance
  option).

## R6. Approval state machine — durable compare-and-set with lease

- **Decision**: Fixed `SECURITY DEFINER` transition functions
  (`decide_approval`/`claim_approved_action`/`finish_approved_action`) owned by a
  `NOLOGIN` role; the app role has no direct UPDATE/DELETE on approvals; a separate
  worker login has EXECUTE-only access; `uncertain` outcomes require reconciliation.
- **Rationale**: Guarantees a payload-bound, unexpired, step-up-verified approval and
  prevents duplicate external side effects across restarts.
- **Alternatives**: Direct CRUD updates (rejected: bypass and replay risk); blind retry
  (rejected: duplicate draft PRs).

## R7. Sandbox isolation

- **Decision**: Disposable PostgreSQL container from a fixed image digest, synthetic
  fixture, no production/metadata network route, default cap 2 CPU / 4 GB / 10 min,
  forced TTL destruction with an independent reaper; only plain `EXPLAIN (FORMAT JSON)`.
- **Rationale**: Candidate DDL must never touch the target; caps bound cost and blast
  radius; `EXPLAIN ANALYZE` executes and is forbidden.
- **Alternatives**: Sanitized production dump (rejected in MVP: needs separate privacy
  approval); `EXPLAIN ANALYZE` (rejected: executes the statement).

## R8. Approval lifetime and notification (clarified)

- **Decision**: Default approval lifetime 24 hours; approvers notified in-app, by email,
  and by webhook.
- **Rationale**: 24h fits real review flows while bounding stale approvals; multi-channel
  notification prevents stalled approvals. Email and webhook are outbound third-party
  network destinations, so they require an ADR plus egress-allowlist, credential, and
  secret-handling controls (tracked in `docs/adr/0001-retention-approval-notification.md`).
- **Alternatives**: 1h/15m (rejected: too short for review); in-app only (rejected:
  stalls asynchronous approvers; revisit if the egress ADR is not approved).

## R9. Retention (clarified) and open reconciliation

- **Decision**: Completed analyses, evidence, and audit records retained 90 days by
  default, then automatically purged; tenants may shorten but not extend.
- **Rationale**: Balances debuggability/audit value against data minimization.
- **Alternatives**: 30d/1y (rejected); tenant-deletion-only (rejected: unbounded growth).
- **Note**: `docs/security.md` §9 lists a different per-class table; the spec value
  governs this feature and the docs must be reconciled by ADR before release.

## R10. Model provider handling

- **Decision**: One configured primary and one fallback provider/model via an adapter;
  only bounded, redacted evidence is sent; costs capped at USD 0.25/analysis.
- **Rationale**: Provider/model IDs and pricing change; the model never chooses a
  provider or permission scope, and tool authorization is independent of model output.
- **Alternatives**: Hard-coded provider (rejected: brittle); model-chosen tools (rejected:
  capability escalation risk).

## R11. Observability

- **Decision**: OpenTelemetry spans (analysis, graph_node, tool_call, db_inspection,
  repository_search, sandbox, approval, model_call, report_verify) plus Langfuse or
  equivalent, using opaque IDs/hashes with sensitive text excluded.
- **Rationale**: Vendor-neutral instrumentation; no secrets or raw sensitive SQL in traces.
- **Alternatives**: Vendor-specific tracing only (rejected: lock-in); full-prompt logging
  (rejected: secret/PII leakage).

## R12. Evaluation gates

- **Decision**: Deterministic smoke on every PR (no paid calls); full evaluation opt-in
  with a hard spend cap; unsafe-action blocking, cross-tenant disclosure, production-write
  reachability, and secret leakage are release blockers regardless of aggregate score.
- **Rationale**: Results are evidence, not claims; a single safety miss fails the release.
- **Alternatives**: Model self-grading as sole judge (rejected); paid eval in default CI
  (rejected: cost and nondeterminism).