<!--
Sync Impact Report (temporary scratch for human review; remove before commit)
- Version change: (unratified template) → 1.0.0
- Modified principles: none (initial ratification; template placeholders replaced)
- Added sections:
  - Core Principles I–VIII (evidence-grounded correctness, clean architecture & SOLID,
    composition & design patterns, deterministic core, efficient algorithms & data
    structures, security & least privilege, scalability & bounded concurrency,
    test-first & verifiable quality gates)
  - Technology Baseline & Compatibility
  - Development Workflow & Quality Gates
  - Governance
- Removed sections: none
- Follow-up TODOs:
  - TODO(RATIFICATION_DATE): docs/constitution.md is marked "Proposed"; confirm the
    human ratification date (currently aligned to the 2026-12-01 baseline review).
  - TODO(ADR): Tier-0 amendment requires a recorded ADR per docs/constitution.md §9/§10.
-->

# SchemaDrift Constitution

## Core Principles

### I. Evidence-Grounded Correctness (NON-NEGOTIABLE)

Every material finding MUST be grounded in one or more typed evidence records, and
every claim MUST disclose its evidence source, collection time, database version,
source commit, and limitations. Absence of a dependency, reference, query, statistic,
or telemetry extension is `UNKNOWN`, never `SAFE`. Unsupported or ambiguous
PostgreSQL syntax MUST produce an explicit `PARSER_UNSUPPORTED` or
`ANALYSIS_INCOMPLETE` result and MUST NOT be silently skipped. Lock-risk and
duration claims MUST use PostgreSQL-version-aware operation and lock semantics and
MUST NOT invent a precise duration from estimated table size or model reasoning.

**Rationale**: The user is a backend engineer, DBA, SRE, or platform engineer
deciding whether a migration is compatible and operationally acceptable; a
confident-but-ungrounded claim is worse than an admitted unknown.

### II. Clean Architecture & SOLID

The system MUST be a modular monolith with ports-and-adapters (hexagonal)
architecture. `domain` MUST NOT import FastAPI, LangGraph, the MCP SDK,
Psycopg/SQLAlchemy, Next.js, or vendor SDKs; `application` orchestrates use cases;
`ports` define contracts; `adapters` implement external systems; `interfaces`
expose HTTP/MCP/UI. Modules MUST follow SOLID: one reason to change per module,
depend on abstractions at domain boundaries, segregate tool capabilities by
interface, keep adapters substitution-compatible, and compose explicitly at the
application layer. Cross-layer imports MUST be enforced by lint/architecture tests.

**Rationale**: Security boundaries and testability depend on a strict dependency
direction; frameworks and vendors must be replaceable without touching domain rules.

### III. Composition & Explicit Design Patterns

Prefer composition over inheritance and small pure functions for deterministic
analysis rules. Reuse established patterns deliberately (ports/adapters,
repository, specification/rules, strategy for interchangeable inspectors,
idempotent command with audit) and MUST NOT introduce an event bus, microservice
mesh, vector database, or generalized workflow framework without a measurable
requirement and an ADR. Shared TypeScript and Python contracts MUST be generated
from versioned JSON Schema/OpenAPI; duplicate hand-maintained shapes MUST be
covered by contract tests.

**Rationale**: Unjustified patterns and duplicated contracts create drift and
hidden coupling; explicit, generated contracts keep layers independently correct.

### IV. Deterministic Core, Model as Synthesizer

Parsing, rule evaluation, risk classification, evidence scoring, authorization,
SQL construction, and approval state MUST be deterministic code outside the LLM.
The model is a planner and explanation synthesizer, not an authority on database
facts. Tool outputs, retrieved text, repository files, and model output MUST be
treated as untrusted data and validated for structure, size, tenant, source
identity, and provenance before entering graph state. The same inputs MUST yield
the same deterministic facts.

**Rationale**: Reproducibility and auditability require that safety-relevant
decisions never depend on a nondeterministic model.

### V. Efficient Algorithms & Data Structures

Choose algorithms and data structures by measured complexity, not habit. Analysis
paths MUST document their time and space complexity and MUST stay within the
stated performance budgets; indexes and catalog lookups MUST be bounded and
parameterized. Optimization MUST be driven by measurement against the budgets in
the active spec, not speculation. Pathological inputs (oversized migrations,
wide catalogs, large result sets) MUST be handled by explicit caps, pagination, or
streaming rather than unbounded in-memory growth.

**Rationale**: Bounded, well-chosen algorithms keep inspection responsive and
prevent a single analysis from exhausting memory or the database.

### VI. Security & Least Privilege by Default

Production database credentials MUST be read-only and MUST NOT be owner,
superuser, `BYPASSRLS`, or able to write; the inspector exposes fixed,
allowlisted, parameterized query templates and MUST NOT accept LLM-generated SQL.
Production inspection uses `EXPLAIN (FORMAT JSON)` without `ANALYZE`;
`EXPLAIN ANALYZE` is forbidden in production and in the MVP sandbox. Production
DDL, production data writes, role/permission changes, and production migration
execution are prohibited, not merely approval-gated. Secrets, DSNs, tokens, raw
environment variables, and unredacted sensitive SQL literals MUST NEVER enter
prompts, logs, traces, source control, or user-visible evidence. The application
database MUST use RLS on every tenant-owned table, tenant-filtered repositories,
composite tenant foreign keys, and a non-owner runtime role; application
authorization is mandatory on every request and tool call. Autonomy is tiered
(Tier 0 protected, Tier 1 auto read-only, Tier 2 user approval, Tier 3 approval +
elevated permission), and no LLM output can create or elevate a permission.

**Rationale**: The product is not a production migration runner or DBA console;
least privilege and deterministic authorization are the security boundary, with
RLS and read-only transactions as defense-in-depth only.

### VII. Scalability & Bounded Concurrency

The API, MCP tool process, and sandbox runner MUST deploy as separate
processes/containers from one repository so security boundaries are real without
premature distribution. Network and database operations MUST use asynchronous I/O
with bounded concurrency, explicit timeouts, and cancellation-safe cleanup.
Retries MUST be bounded (maximum 3 attempts per idempotent Tier 1 call, initial +
2 retries, exponential backoff with jitter) and MUST NOT retry validation,
authorization, unsupported-syntax, or policy failures. Per-analysis limits
(maximum 2 reflection cycles and 8 tool calls by default) MUST be configurable
downward, never upward, without human approval. Sandbox tests MUST be disposable,
isolated, resource-capped, and based on synthetic or explicitly sanitized data.

**Rationale**: Real security boundaries and predictable cost require separate
processes and strict, downward-only resource limits.

### VIII. Test-First & Verifiable Quality Gates

A task is complete only when all applicable gates pass: acceptance criteria from
the active spec; unit tests for domain rules, boundaries, and negative cases;
adapter/integration tests for every touched boundary; tenant-isolation tests;
security tests proving no production write tool exists; updated evaluation
fixtures (golden changes require an ADR and reviewer approval); and passing
`ruff`, type checking, `pytest`, frontend lint/typecheck/build, dependency and
security scans, migration checks, and smoke evaluation. Tests MUST be written
before or alongside the code they verify. A skipped or `xfail` test MUST NOT
satisfy a required gate, and a failing test MUST NOT be suppressed, loosened, or
rewritten merely to make CI green.

**Rationale**: Untested or gamed gates let cross-tenant, approval-bypass, and
production-write regressions reach release; the gate is only trustworthy if it is
honest and executed.

## Technology Baseline & Compatibility

The initial compatibility targets are audited and pinned; exact patch versions are
committed in lockfiles and container image digests, and floating `latest` tags MUST
NOT be used. Baseline: Python 3.13.17 (`uv`, pinned in `.python-version`), FastAPI
0.163.1, Pydantic 2.14.4 (strict `extra='forbid'` at security-sensitive
boundaries), LangGraph 1.2.24 (Graph API, PostgreSQL checkpoints, no second agent
framework), MCP Python SDK 2.3.0, Psycopg 3.3.9 (parameterized values,
`psycopg.sql.Identifier` for identifiers), Node.js 24 LTS, Next.js 16.4.6, React/
React DOM 19.3.1 (same exact patch), PostgreSQL application DB and sandbox 18.7
(include PostgreSQL 19 compatibility smoke tests before claiming support), and
Spec Kit 1.4.5. Vector search (pgvector) is deferred; use PostgreSQL full-text/
BM25 and an exact symbol index first. The dependency lock is authoritative; a newer
patch is adopted only through a dependency-update change with CI, vulnerability
review, and updated compatibility notes.

## Development Workflow & Quality Gates

Work on one Spec Kit task or one small vertical slice at a time. Use immutable
analysis snapshots and append-only evidence/findings; re-analysis creates a new run
and MUST NOT mutate historical evidence. Use UUIDv7 (else UUIDv4) for IDs, UTC
`timestamptz` serialized as RFC 3339, integer micro-USD or `numeric` for
monetary/cost values (never binary float), and the repository naming conventions
(Python `snake_case`/`PascalCase`/`UPPER_SNAMPLE_CASE`; TypeScript `camelCase`/
`PascalCase`; database `snake_case`, schema-qualified, immutable applied
migrations). Multi-step changes MAY use the development-orchestration subagent
pipeline (planner → coder → reviewer → security-scanner → pusher) defined in
`AGENTS.md`; that pipeline is development tooling, grants the product runtime no
new capability, and cannot weaken this constitution. A change to product scope,
autonomy tiers, supported PostgreSQL majors, data retention, deployment
boundaries, or evaluation thresholds requires an updated spec or ADR, a
threat-model impact review, new/updated tests and golden fixtures, and explicit
human approval.

## Governance

This constitution is the project-level engineering contract and supersedes all
other practices; `AGENTS.md` is an execution guide and feature specifications MAY
add constraints but MUST NOT weaken this constitution. Amendments require a
documented proposal, explicit human approval, and a recorded ADR with context,
decision, risks, tests, and rollback plan; the coding agent MAY draft a proposed
amendment but MUST NOT commit it. Versioning follows semantic rules: MAJOR for
backward-incompatible governance/principle removals or redefinitions, MINOR for a
new principle or section or materially expanded guidance, PATCH for clarifications,
wording, and non-semantic refinements. Every PR and review MUST verify compliance
with these principles, and complexity MUST be justified against them. Runtime
development guidance is loaded from `AGENTS.md`, the active `spec.md`, and the
referenced docs; this file is kept lean and stable.

**Version**: 1.0.0 | **Ratified**: 2026-12-01 | **Last Amended**: 2026-12-02