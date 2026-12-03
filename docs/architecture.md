# SchemaDrift — Architecture and Data Model

**Version:** 1.0.0  
**Architecture style:** Modular monolith, ports-and-adapters, vertical-slice delivery  
**Baseline audited:** 2026-12-01

## 1. Architecture decisions

| Decision | Choice | Reason / trade-off |
|---|---|---|
| Application shape | Modular monolith in one repository | One deployable product and shared contracts reduce coordination cost; isolate only the MCP tool process and sandbox runner where credentials/OS privileges differ. |
| Backend | FastAPI + Python 3.13 | Strong typed API and mature async/PostgreSQL ecosystem. |
| Agent | LangGraph 1.2.x Graph API | Explicit bounded graph, checkpointing and interrupt/resume; do not combine with Pydantic AI in MVP. |
| Database | PostgreSQL 18.7 | Mature supported baseline; PostgreSQL 19 compatibility is tested separately before it is claimed. PostgreSQL 14 is excluded because it reached end of support on 2026-11-12. |
| Database access | Psycopg 3 + explicit query repositories | Direct SQL keeps inspection templates visible and auditable; use ORM only for ordinary application persistence if it materially improves maintainability. |
| Retrieval | PostgreSQL FTS/BM25 + exact symbol index | Exact code/schema symbol matching is the primary need; embeddings are deferred until evaluation proves a measurable gap. |
| MCP | Separate process/container, same Python package and repository | Gives tools a smaller credential and network surface without a premature microservice estate. |
| Sandbox | Ephemeral isolated PostgreSQL container/worker | Prevents candidate migration execution on the target database; requires strict lifecycle/resource controls. |
| Frontend | Next.js 16 App Router + TypeScript | Supports a separate, server-rendered review UI; no database/tool credentials reach the browser. |
| External model | Provider adapter configured by deployment | Model identifiers/pricing change; configuration is pinned per run and provider is replaceable. |
| Observability | OpenTelemetry traces + Langfuse (or equivalent) | Keep instrumentation vendor-neutral; never export secrets or raw sensitive SQL. |

## 2. Component boundaries and data flow

### 2.1 System components

1. **Next.js web application (`apps/web`)** — authenticated UI, file upload, report presentation, evidence drill-down, approval drawer, and SSE progress. It does not connect to target PostgreSQL or call MCP directly.
2. **FastAPI application (`apps/api`)** — validates OIDC JWTs, resolves tenant membership, creates analysis runs, authorizes resources, exposes REST/SSE endpoints, and reads/writes the application database through tenant-aware repositories.
3. **Application/domain package (`packages/python`)** — domain entities, SQL migration parser adapter, PostgreSQL rule engine, evidence/citation verifier, risk classifier, proposal model, and use-case ports. It has no framework or vendor imports.
4. **LangGraph orchestrator (`apps/api/src/schemadrift/agent`)** — bounded Plan/Act/Reflect/Report graph. It receives an authorized `AnalysisContext`, calls tool ports, validates all outputs, checkpoints state, and interrupts before Tier-2/Tier-3 actions.
5. **MCP tool server (`apps/mcp`)** — exposes only reviewed, typed tools. It authenticates the API/orchestrator service, validates tenant and capability claims, pins tool schemas/descriptions, and dispatches to fixed application services. It never accepts arbitrary SQL.
6. **PostgreSQL inspector adapter** — separate read-only DB pool to registered targets; only fixed, versioned catalog/statistics query templates are available. The `schemadrift_target_ro` role is provisioned on each target PostgreSQL cluster by its DBA, not created in the SchemaDrift application database. Target credentials live in a secret manager, not app tables.
7. **Repository indexer** — obtains a repository snapshot through a GitHub App read-only installation token or safe ZIP upload, pins the commit SHA, extracts only permitted regular files, redacts secrets, and builds a tenant-scoped symbol/FTS index. It does not execute repository content.
8. **Runbook retriever** — FTS/BM25 over a tenant-scoped, versioned index; returned snippets remain untrusted and carry content hashes and source paths.
9. **Sandbox orchestrator/runner (`apps/sandbox-runner`)** — creates a disposable DB from a fixed image and synthetic/sanitized fixture, applies a constrained candidate migration only after Tier-2 approval, obtains plain EXPLAIN plans, enforces limits, and destroys all resources.
10. **Application PostgreSQL (`db/app`)** — tenant-scoped projects, connection profiles, repository snapshots, analyses, evidence, findings, proposals, approvals, tool audit, and audit events. RLS and composite foreign keys enforce tenant boundaries.
11. **Checkpoint store (`agent_state` schema)** — LangGraph-compatible checkpoint tables with tenant-isolating RLS. Graph state is private to backend services; users cannot query checkpoint tables directly.
12. **GitHub App** — read-only repository contents/metadata for analysis; separate, minimal pull-request write permission is used only for a human-approved Tier-3 draft PR. Review comments are deferred from MVP.
13. **Model provider adapter** — supports one configured primary and one configured fallback provider/model. Only bounded, redacted evidence is sent. Tool authorization never depends on model output.
14. **OpenTelemetry collector / Langfuse** — traces graph stages, latency, model token usage, tool outcomes, and policy decisions using opaque IDs/hashes. Sensitive text is excluded by default.

### 2.2 Request flow

1. The browser obtains an OIDC session and calls the API. The API validates signature, issuer, audience, expiry, and membership; the BFF proxies same-origin with single-use, short-TTL upstream tokens (unique `jti`, replay-rejected) per ADR-0008. It does not trust client-supplied `tenant_id`.
2. The API stores the migration artifact in encrypted object storage and records the tenant-bound metadata/hash. The analysis run pins database-profile revision, repository commit SHA, rule version, parser version, and model configuration.
3. The agent loads a tenant-scoped immutable context and runs deterministic parsing. Parse errors, unsupported constructs, and ambiguous names become explicit diagnostics.
4. The planner receives only the parsed object summary and tool schemas currently authorized for the tenant. It selects a finite set of inspection tasks; the server validates each plan before dispatch.
5. MCP calls are authenticated with service identity and audience-bound token. The MCP server checks tenant, actor, analysis ownership, capability scope, tool version/hash, and tier. Catalog/statistics tools use prewritten parameterized queries.
6. Repository and runbook retrieval return bounded, redacted evidence records. Tool outputs are validated and tagged with provenance before they enter graph state.
7. Deterministic rules correlate migration statements, catalog objects, telemetry and source references. The LLM may explain the evidence and draft an alternative plan, but cannot create or upgrade evidence.
8. If sandbox validation is requested, the graph interrupts for Tier-2 approval, then the sandbox service creates a disposable database on a private network. Candidate DDL is applied only to the sandbox under an allowlist.
9. The sandbox returns environment fingerprint and plain `EXPLAIN (FORMAT JSON)` plans. Plan differences are described as estimates, not runtime benchmark results.
10. The verifier checks every factual claim/citation against evidence IDs; report is persisted as an immutable version.
11. Before GitHub creates a draft PR, the graph persists the exact action and calls `interrupt()`. After approval and reauthorization, it posts idempotently and records the returned URL/ID.
12. The browser renders the report and complete coverage/limitations. If a step failed, the status is partial/failed rather than silently green.

### 2.3 System diagram

```mermaid
flowchart LR
  U[Developer / Approver] --> WEB[Next.js Web]
  WEB --> API[FastAPI API + AuthZ]
  API --> APPDB[(Application PostgreSQL<br/>RLS)]
  API --> GRAPH[LangGraph Orchestrator]
  GRAPH --> MCP[MCP Tool Server<br/>Pinned tools + scopes]
  MCP --> TARGET[(Target PostgreSQL<br/>Read-only role)]
  MCP --> IDX[Repository + Runbook Index]
  GRAPH --> MODEL[Primary / Fallback Model]
  GRAPH --> CHECK[(Tenant-scoped Checkpoints)]
  GRAPH --> SBX[Sandbox Runner]
  SBX --> TEMP[(Disposable PostgreSQL<br/>No production route)]
  GRAPH --> GH[GitHub App<br/>Tier-3 only]
  API --> OBS[OpenTelemetry / Langfuse]
  GRAPH --> OBS
```

## 3. Clean Architecture and repository layout

```text
schemadrift/
├── AGENTS.md
├── constitution.md
├── README.md
├── SETUP.md
├── .python-version
├── .nvmrc
├── pyproject.toml
├── uv.lock
├── apps/web/package.json          # npm-managed frontend package
├── apps/web/package-lock.json
├── .specify/
│   └── memory/constitution.md
├── specs/
│   └── 001-schema-migration-guardian/
│       ├── spec.md
│       ├── plan.md                # generated by Spec Kit after clarification
│       ├── tasks.md               # generated by Spec Kit after plan
│       └── checklists/
├── apps/
│   ├── web/                       # Next.js App Router
│   │   ├── app/
│   │   ├── components/
│   │   ├── features/
│   │   ├── lib/auth/
│   │   └── tests/
│   ├── api/                       # FastAPI composition root
│   │   ├── src/schemadrift/
│   │   │   ├── api/               # routers, request/response schemas
│   │   │   ├── application/        # use cases, commands, queries, DTOs
│   │   │   ├── agent/              # LangGraph graph, state, policies
│   │   │   ├── infrastructure/    # DB, OIDC, object store, model, telemetry
│   │   │   ├── security/           # authz, approvals, secret redaction
│   │   │   └── main.py
│   │   └── tests/
│   ├── mcp/                       # separate process, reviewed tool facade
│   │   ├── src/schemadrift_mcp/
│   │   │   ├── contracts/
│   │   │   ├── tools/
│   │   │   ├── auth/
│   │   │   ├── registry/
│   │   │   └── server.py
│   │   └── tests/
│   └── sandbox-runner/            # privileged boundary; no API secrets
│       ├── src/
│       └── tests/
├── packages/
│   ├── python/src/schemadrift_core/
│   │   ├── domain/
│   │   ├── application/ports/
│   │   ├── analysis/parser/
│   │   ├── analysis/rules/
│   │   ├── analysis/evidence/
│   │   └── contracts/
│   └── contracts/                 # JSON Schema/OpenAPI generated contracts
├── db/
│   ├── migrations/
│   ├── roles/
│   ├── query_templates/            # reviewed SQL only
│   └── fixtures/
├── evals/
│   ├── golden/
│   ├── smoke/
│   ├── scenarios/
│   └── reports/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── security/
│   ├── contract/
│   └── architecture/
├── scripts/ci/
├── docs/
│   ├── architecture.md
│   ├── security.md
│   ├── evaluation.md
│   ├── plan.md
│   └── portfolio.md
└── infra/
    ├── docker/
    ├── compose/
    └── deploy/
```

### Dependency rules

- `domain` imports only standard library and small domain-value libraries.
- `application` depends on domain and abstract ports; no framework, SQL driver, LLM or MCP imports.
- `infrastructure` implements ports and may depend on PostgreSQL/provider SDKs.
- `api`, `agent`, `mcp`, and `sandbox-runner` are interface/composition layers.
- Frontend calls only the FastAPI public API; it never connects to Postgres, MCP, or the sandbox network.
- `sandbox-runner` receives a one-run capability token and no application DB password, GitHub token, model API key, or object-store write credential.
- Enforce imports with `import-linter` or an equivalent architecture test. A failed boundary test is a CI failure.

### Patterns and algorithms used deliberately

- **Ports and Adapters:** `TargetDatabaseInspector`, `RepositorySnapshotProvider`, `RunbookSearch`, `ModelGateway`, `ApprovalStore`, `CheckpointStore`, `ObjectStore`, and `GitHubDraftPublisher` are ports. Psycopg, GitHub App, LangGraph checkpointer, model vendors and object storage implement adapters.
- **Repository + Unit of Work:** persistence adapters expose tenant-required methods such as `get_analysis(tenant_id, analysis_id)` and transaction scopes that set/reset `app.tenant_id` locally.
- **Strategy:** PostgreSQL-major-specific parser capabilities and DDL lock/risk matrices are selected by an explicit version strategy; unsupported versions return unknown/unsupported rather than falling through to a default.
- **Specification/Rule Engine:** each deterministic hazard rule has a stable `rule_id`, version, preconditions, evidence requirements, severity/status mapping, remediation guidance and focused tests. Rules are pure functions over normalized AST/catalog/evidence DTOs.
- **State Machine + Compare-and-Set:** analysis and approval transitions are explicit finite-state transitions; only approved, unexpired, hash-matching actions can be claimed.
- **Outbox/Reconciliation:** an approved action is durable before side effects; external execution is idempotent by action key and reconciled after ambiguous network failures.
- **Adapter Registry/Factory:** model and external adapters are constructed from validated deployment configuration; the model never chooses a provider or permission scope.
- **Bounded graph traversal and indexes:** object dependencies use adjacency lists; symbols use composite hash-map keys; retrieval uses tenant/version-filtered top-k. Every algorithm has explicit row/depth/time limits.

## 4. Domain model

Core aggregates:

- **Tenant** — security and retention boundary.
- **DatabaseConnectionProfile** — metadata and secret-manager reference for an allowlisted target; no raw DSN in a normal table.
- **RepositorySnapshot** — immutable tenant-owned commit reference and index fingerprint.
- **AnalysisRun** — immutable analysis context and lifecycle state.
- **Evidence** — provenance record from parser, database, query statistics, repository or runbook source.
- **Finding** — deterministic risk rule result with evidence links and status.
- **MigrationProposal** — versioned candidate expand-contract plan; never executable in production.
- **Approval** — action-hash-bound human decision.
- **ToolInvocation / AuditEvent** — append-only operational/security record.

Aggregate root is `AnalysisRun`; findings, evidence and proposals are addressed through the owning run and tenant. Re-running analysis produces a new `analysis_id`.

## 5. Application database DDL

The DDL below is the target logical schema for MVP. Apply it through reviewed, versioned migrations under a migration-owner role. Ordinary runtime roles are not object owners and do not have `BYPASSRLS`; the one controlled non-login membership-resolver exception is documented in §5.7.

### 5.1 Roles and schemas

```sql
CREATE ROLE schemadrift_migrator NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
CREATE ROLE schemadrift_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
CREATE ROLE schemadrift_checkpoint LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
CREATE ROLE schemadrift_audit_writer LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
CREATE ROLE schemadrift_approval_worker LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
-- Non-login, non-BYPASSRLS capability owner for fixed approval transition functions.
CREATE ROLE schemadrift_approval_transition NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
-- Non-login capability used only by one fixed SECURITY DEFINER membership lookup function.
CREATE ROLE schemadrift_membership_resolver NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT BYPASSRLS;

CREATE SCHEMA app AUTHORIZATION schemadrift_migrator;
CREATE SCHEMA agent_state AUTHORIZATION schemadrift_migrator;
REVOKE ALL ON SCHEMA app, agent_state FROM PUBLIC;
GRANT USAGE ON SCHEMA app TO schemadrift_app, schemadrift_audit_writer,
  schemadrift_approval_worker, schemadrift_approval_transition,
  schemadrift_membership_resolver;
GRANT USAGE ON SCHEMA agent_state TO schemadrift_checkpoint;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA agent_state TO schemadrift_checkpoint;
ALTER DEFAULT PRIVILEGES FOR ROLE schemadrift_migrator IN SCHEMA agent_state
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO schemadrift_checkpoint;
```

For clarity, the application DB stores only metadata and references. Uploaded source files and large artifacts live in encrypted object storage under tenant-scoped object keys. Never store credentials or raw DSNs in the tables below.

### 5.2 Tenant and identity tables

```sql
CREATE TABLE app.tenants (
  id uuid PRIMARY KEY,
  slug text NOT NULL UNIQUE,
  display_name text NOT NULL,
  status text NOT NULL CHECK (status IN ('active','suspended','deleted')),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE app.users (
  id uuid PRIMARY KEY,
  oidc_issuer text NOT NULL,
  oidc_subject text NOT NULL,
  email_hash bytea NOT NULL,
  display_name text,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (oidc_issuer, oidc_subject)
);

CREATE TABLE app.tenant_memberships (
  tenant_id uuid NOT NULL REFERENCES app.tenants(id) ON DELETE RESTRICT,
  user_id uuid NOT NULL REFERENCES app.users(id) ON DELETE RESTRICT,
  role text NOT NULL CHECK (role IN ('owner','engineer','approver','auditor')),
  status text NOT NULL CHECK (status IN ('active','invited','revoked')),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, user_id)
);
```

`tenants` and `users` are identity roots, not tenant-scoped tables; all access still goes through authenticated services. Membership rows are tenant-scoped and RLS-protected. Do not expose global user lookup APIs.

### 5.3 Projects, database profiles and repository snapshots

```sql
CREATE TABLE app.projects (
  tenant_id uuid NOT NULL REFERENCES app.tenants(id) ON DELETE RESTRICT,
  id uuid NOT NULL,
  name text NOT NULL,
  description text,
  status text NOT NULL CHECK (status IN ('active','archived')),
  created_by uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id, created_by) REFERENCES app.tenant_memberships(tenant_id, user_id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, name)
);

CREATE TABLE app.database_connection_profiles (
  tenant_id uuid NOT NULL REFERENCES app.tenants(id) ON DELETE RESTRICT,
  id uuid NOT NULL,
  project_id uuid NOT NULL,
  display_name text NOT NULL,
  target_environment text NOT NULL CHECK (target_environment IN ('local','development','staging','production_read_only')),
  secret_ref text NOT NULL,
  allowed_host_fingerprint text NOT NULL,
  expected_database_name text NOT NULL,
  allowed_schemas text[] NOT NULL,
  tls_required boolean NOT NULL DEFAULT true,
  postgres_major_min integer NOT NULL DEFAULT 15,
  postgres_major_max integer NOT NULL DEFAULT 18,
  status text NOT NULL CHECK (status IN ('active','revoked','unavailable')),
  revision integer NOT NULL DEFAULT 1,
  created_by uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES app.projects(tenant_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, created_by) REFERENCES app.tenant_memberships(tenant_id, user_id) ON DELETE RESTRICT
);

CREATE TABLE app.repository_snapshots (
  tenant_id uuid NOT NULL REFERENCES app.tenants(id) ON DELETE RESTRICT,
  id uuid NOT NULL,
  project_id uuid NOT NULL,
  provider text NOT NULL CHECK (provider IN ('github_app','zip_upload','sample_fixture')),
  repository_key text NOT NULL,
  commit_sha text NOT NULL,
  default_branch text,
  source_manifest_ref text NOT NULL,
  index_version text NOT NULL,
  file_count integer NOT NULL CHECK (file_count >= 0),
  total_bytes bigint NOT NULL CHECK (total_bytes >= 0),
  ingest_status text NOT NULL CHECK (ingest_status IN ('queued','ready','partial','failed')),
  coverage jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES app.projects(tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, repository_key, commit_sha)
);

CREATE TABLE app.repository_files (
  tenant_id uuid NOT NULL REFERENCES app.tenants(id) ON DELETE RESTRICT,
  id uuid NOT NULL,
  repository_snapshot_id uuid NOT NULL,
  path text NOT NULL,
  language text NOT NULL,
  content_hash bytea NOT NULL,
  byte_size bigint NOT NULL CHECK (byte_size >= 0),
  redaction_state text NOT NULL CHECK (redaction_state IN ('clean','redacted','blocked','unknown')),
  indexed_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id, repository_snapshot_id) REFERENCES app.repository_snapshots(tenant_id, id) ON DELETE CASCADE,
  UNIQUE (tenant_id, repository_snapshot_id, path)
);

CREATE TABLE app.repository_symbols (
  tenant_id uuid NOT NULL REFERENCES app.tenants(id) ON DELETE RESTRICT,
  id uuid NOT NULL,
  repository_snapshot_id uuid NOT NULL,
  repository_file_id uuid NOT NULL,
  symbol_kind text NOT NULL CHECK (symbol_kind IN ('table','column','index','constraint','orm_field','sql_reference','unknown')),
  schema_name text,
  relation_name text,
  column_name text,
  normalized_symbol text NOT NULL,
  line_start integer NOT NULL CHECK (line_start > 0),
  line_end integer NOT NULL CHECK (line_end >= line_start),
  match_engine text NOT NULL,
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id, repository_snapshot_id) REFERENCES app.repository_snapshots(tenant_id, id) ON DELETE CASCADE,
  FOREIGN KEY (tenant_id, repository_file_id) REFERENCES app.repository_files(tenant_id, id) ON DELETE CASCADE
);
CREATE INDEX idx_repo_symbols_lookup ON app.repository_symbols (tenant_id, repository_snapshot_id, normalized_symbol);

CREATE TABLE app.runbook_documents (
  tenant_id uuid NOT NULL REFERENCES app.tenants(id) ON DELETE RESTRICT,
  id uuid NOT NULL,
  project_id uuid NOT NULL,
  path text NOT NULL,
  title text NOT NULL,
  content_hash bytea NOT NULL,
  index_version text NOT NULL,
  ingested_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES app.projects(tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, path, content_hash)
);

CREATE TABLE app.runbook_passages (
  tenant_id uuid NOT NULL REFERENCES app.tenants(id) ON DELETE RESTRICT,
  id uuid NOT NULL,
  document_id uuid NOT NULL,
  passage_number integer NOT NULL CHECK (passage_number >= 0),
  heading text,
  redacted_body text NOT NULL,
  search_vector tsvector GENERATED ALWAYS AS (to_tsvector('english', coalesce(heading, '') || ' ' || redacted_body)) STORED,
  content_hash bytea NOT NULL,
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id, document_id) REFERENCES app.runbook_documents(tenant_id, id) ON DELETE CASCADE,
  UNIQUE (tenant_id, document_id, passage_number)
);
CREATE INDEX idx_runbook_passages_fts ON app.runbook_passages USING gin (search_vector);
```

### 5.4 Analysis, artifacts, evidence and findings

```sql
CREATE TABLE app.analysis_runs (
  tenant_id uuid NOT NULL REFERENCES app.tenants(id) ON DELETE RESTRICT,
  id uuid NOT NULL,
  project_id uuid NOT NULL,
  database_profile_id uuid NOT NULL,
  repository_snapshot_id uuid,
  requested_by uuid NOT NULL,
  migration_artifact_ref text NOT NULL,
  migration_sha256 bytea NOT NULL,
  parser_version text NOT NULL,
  rule_set_version text NOT NULL,
  model_config_version text NOT NULL,
  postgres_server_version text,
  thread_id text NOT NULL,
  status text NOT NULL CHECK (status IN ('queued','running','partial','complete','awaiting_approval','failed','cancelled')),
  started_at timestamptz,
  completed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  error_code text,
  coverage jsonb NOT NULL DEFAULT '{}'::jsonb,
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES app.projects(tenant_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, database_profile_id) REFERENCES app.database_connection_profiles(tenant_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, repository_snapshot_id) REFERENCES app.repository_snapshots(tenant_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, requested_by) REFERENCES app.tenant_memberships(tenant_id, user_id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, thread_id)
);

CREATE TABLE app.analysis_artifacts (
  tenant_id uuid NOT NULL REFERENCES app.tenants(id) ON DELETE RESTRICT,
  id uuid NOT NULL,
  analysis_id uuid NOT NULL,
  artifact_kind text NOT NULL CHECK (artifact_kind IN ('migration_sql','repo_manifest','report_json','sandbox_log','plan_json')),
  object_ref text NOT NULL,
  sha256 bytea NOT NULL,
  byte_size bigint NOT NULL CHECK (byte_size >= 0),
  content_type text NOT NULL,
  redaction_state text NOT NULL CHECK (redaction_state IN ('not_required','redacted','blocked','unknown')),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id, analysis_id) REFERENCES app.analysis_runs(tenant_id, id) ON DELETE CASCADE
);

CREATE TABLE app.evidence (
  tenant_id uuid NOT NULL REFERENCES app.tenants(id) ON DELETE RESTRICT,
  id uuid NOT NULL,
  analysis_id uuid NOT NULL,
  evidence_type text NOT NULL CHECK (evidence_type IN ('migration_ast','catalog','query_stat','activity_snapshot','repository_reference','runbook','sandbox_plan','rule_calculation')),
  source_ref jsonb NOT NULL,
  observed_at timestamptz NOT NULL,
  source_version text,
  content_hash bytea NOT NULL,
  redacted_excerpt text,
  structured_value jsonb NOT NULL DEFAULT '{}'::jsonb,
  validity text NOT NULL CHECK (validity IN ('valid','partial','stale','conflicted','invalid')),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id, analysis_id) REFERENCES app.analysis_runs(tenant_id, id) ON DELETE CASCADE
);

CREATE TABLE app.findings (
  tenant_id uuid NOT NULL REFERENCES app.tenants(id) ON DELETE RESTRICT,
  id uuid NOT NULL,
  analysis_id uuid NOT NULL,
  rule_id text NOT NULL,
  rule_version text NOT NULL,
  title text NOT NULL,
  severity text NOT NULL CHECK (severity IN ('critical','high','medium','low','info')),
  confidence text NOT NULL CHECK (confidence IN ('high','medium','low','unknown')),
  status text NOT NULL CHECK (status IN ('confirmed','likely','unknown','not_applicable')),
  summary text NOT NULL,
  affected_objects jsonb NOT NULL DEFAULT '[]'::jsonb,
  source_span jsonb,
  recommendation jsonb NOT NULL DEFAULT '{}'::jsonb,
  reversibility text NOT NULL CHECK (reversibility IN ('reversible','forward_fix_only','backup_restore_required','unknown')),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id, analysis_id) REFERENCES app.analysis_runs(tenant_id, id) ON DELETE CASCADE
);

CREATE TABLE app.finding_evidence (
  tenant_id uuid NOT NULL,
  finding_id uuid NOT NULL,
  evidence_id uuid NOT NULL,
  relation text NOT NULL CHECK (relation IN ('supports','contradicts','context')),
  PRIMARY KEY (tenant_id, finding_id, evidence_id),
  FOREIGN KEY (tenant_id, finding_id) REFERENCES app.findings(tenant_id, id) ON DELETE CASCADE,
  FOREIGN KEY (tenant_id, evidence_id) REFERENCES app.evidence(tenant_id, id) ON DELETE CASCADE
);

```

### 5.5 Proposals and approvals

```sql
CREATE TABLE app.migration_proposals (
  tenant_id uuid NOT NULL REFERENCES app.tenants(id) ON DELETE RESTRICT,
  id uuid NOT NULL,
  analysis_id uuid NOT NULL,
  version integer NOT NULL CHECK (version > 0),
  proposal_json jsonb NOT NULL,
  content_hash bytea NOT NULL,
  status text NOT NULL CHECK (status IN ('draft','validated','rejected','superseded')),
  created_by uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id, analysis_id) REFERENCES app.analysis_runs(tenant_id, id) ON DELETE CASCADE,
  FOREIGN KEY (tenant_id, created_by) REFERENCES app.tenant_memberships(tenant_id, user_id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, analysis_id, version)
);

CREATE TABLE app.sandbox_runs (
  tenant_id uuid NOT NULL REFERENCES app.tenants(id) ON DELETE RESTRICT,
  id uuid NOT NULL,
  analysis_id uuid NOT NULL,
  proposal_id uuid NOT NULL,
  fixture_id text NOT NULL,
  postgres_image_digest text NOT NULL,
  status text NOT NULL CHECK (status IN ('queued','provisioning','running','succeeded','partial','failed','destroyed')),
  resource_limits jsonb NOT NULL,
  environment_fingerprint jsonb,
  runner_resource_ref text,
  cleanup_deadline timestamptz NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  destroyed_at timestamptz,
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id, analysis_id) REFERENCES app.analysis_runs(tenant_id, id) ON DELETE CASCADE,
  FOREIGN KEY (tenant_id, proposal_id) REFERENCES app.migration_proposals(tenant_id, id) ON DELETE RESTRICT
);

CREATE TABLE app.approvals (
  tenant_id uuid NOT NULL REFERENCES app.tenants(id) ON DELETE RESTRICT,
  id uuid NOT NULL,
  analysis_id uuid NOT NULL,
  proposal_id uuid,
  action_type text NOT NULL CHECK (action_type IN ('sandbox_create','sandbox_apply','save_proposal','github_draft_pr')),
  tier smallint NOT NULL CHECK (tier IN (2,3)),
  action_payload jsonb NOT NULL,
  action_hash bytea NOT NULL,
  requested_by uuid NOT NULL,
  decided_by uuid,
  decision text NOT NULL CHECK (decision IN ('pending','approved','rejected','expired','invalidated')),
  requested_at timestamptz NOT NULL DEFAULT now(),
  decided_at timestamptz,
  expires_at timestamptz NOT NULL,
  idempotency_key text NOT NULL,
  execution_status text NOT NULL DEFAULT 'not_started' CHECK (execution_status IN ('not_started','in_progress','succeeded','uncertain','failed')),
  execution_attempts integer NOT NULL DEFAULT 0 CHECK (execution_attempts >= 0),
  execution_lease_expires_at timestamptz,
  execution_started_at timestamptz,
  execution_completed_at timestamptz,
  last_error_code text,
  external_resource_id text,
  external_resource_url text,
  external_result jsonb,
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id, analysis_id) REFERENCES app.analysis_runs(tenant_id, id) ON DELETE CASCADE,
  FOREIGN KEY (tenant_id, proposal_id) REFERENCES app.migration_proposals(tenant_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, requested_by) REFERENCES app.tenant_memberships(tenant_id, user_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, decided_by) REFERENCES app.tenant_memberships(tenant_id, user_id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, idempotency_key)
);
```

### 5.6 Tool and audit tables

```sql
CREATE TABLE app.tool_invocations (
  tenant_id uuid NOT NULL REFERENCES app.tenants(id) ON DELETE RESTRICT,
  id uuid NOT NULL,
  analysis_id uuid NOT NULL,
  actor_id uuid,
  tool_name text NOT NULL,
  tool_version text NOT NULL,
  tool_description_hash bytea NOT NULL,
  autonomy_tier smallint NOT NULL CHECK (autonomy_tier IN (1,2,3)),
  input_hash bytea NOT NULL,
  output_hash bytea,
  status text NOT NULL CHECK (status IN ('started','succeeded','partial','rejected','failed','timed_out')),
  approval_id uuid,
  started_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  duration_ms integer CHECK (duration_ms IS NULL OR duration_ms >= 0),
  error_code text,
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id, analysis_id) REFERENCES app.analysis_runs(tenant_id, id) ON DELETE CASCADE,
  FOREIGN KEY (tenant_id, approval_id) REFERENCES app.approvals(tenant_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, actor_id) REFERENCES app.tenant_memberships(tenant_id, user_id) ON DELETE RESTRICT
);

CREATE TABLE app.audit_events (
  tenant_id uuid NOT NULL REFERENCES app.tenants(id) ON DELETE RESTRICT,
  id uuid NOT NULL,
  actor_id uuid,
  analysis_id uuid,
  event_type text NOT NULL,
  event_at timestamptz NOT NULL DEFAULT now(),
  request_id uuid,
  payload_hash bytea NOT NULL,
  previous_event_hash bytea,
  event_hash bytea NOT NULL,
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id, analysis_id) REFERENCES app.analysis_runs(tenant_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, actor_id) REFERENCES app.tenant_memberships(tenant_id, user_id) ON DELETE RESTRICT
);

CREATE INDEX idx_analysis_runs_tenant_created ON app.analysis_runs (tenant_id, created_at DESC);
CREATE INDEX idx_evidence_analysis_type ON app.evidence (tenant_id, analysis_id, evidence_type);
CREATE INDEX idx_findings_analysis_severity ON app.findings (tenant_id, analysis_id, severity);
CREATE INDEX idx_approvals_pending_expiry ON app.approvals (tenant_id, expires_at) WHERE decision = 'pending';
CREATE INDEX idx_tool_invocations_analysis ON app.tool_invocations (tenant_id, analysis_id, started_at);
CREATE INDEX idx_sandbox_runs_cleanup ON app.sandbox_runs (cleanup_deadline) WHERE destroyed_at IS NULL;
CREATE INDEX idx_audit_events_analysis_time ON app.audit_events (tenant_id, analysis_id, event_at);

-- Runtime grants are explicit and deliberately asymmetric. The web/API role has
-- no DELETE privilege on tenant data and cannot mutate identity memberships.
GRANT SELECT ON app.tenant_memberships TO schemadrift_app;
GRANT SELECT, INSERT, UPDATE ON
  app.projects,
  app.database_connection_profiles,
  app.analysis_runs,
  app.sandbox_runs,
  app.tool_invocations
TO schemadrift_app;
GRANT SELECT, INSERT ON
  app.repository_snapshots,
  app.repository_files,
  app.repository_symbols,
  app.runbook_documents,
  app.runbook_passages,
  app.analysis_artifacts,
  app.evidence,
  app.findings,
  app.finding_evidence,
  app.migration_proposals,
  app.approvals
TO schemadrift_app;
GRANT UPDATE (ingest_status, coverage) ON app.repository_snapshots TO schemadrift_app;
GRANT UPDATE (status) ON app.migration_proposals TO schemadrift_app;
-- Approval payload/hash and decision/execution fields are not directly mutable
-- by the API role. Fixed SECURITY DEFINER functions below own transitions.
GRANT SELECT ON app.audit_events TO schemadrift_app;
GRANT SELECT, INSERT ON app.audit_events TO schemadrift_audit_writer;
REVOKE UPDATE, DELETE, TRUNCATE ON app.audit_events FROM schemadrift_app, schemadrift_audit_writer;
REVOKE ALL PRIVILEGES ON app.tenants, app.users FROM schemadrift_app, schemadrift_audit_writer, schemadrift_checkpoint;

-- The transition-function owner can read approval/membership rows and update
-- only state-machine columns. It is NOLOGIN, does not own tables, and has no
-- BYPASSRLS. The API and worker receive EXECUTE on separate fixed functions.
GRANT SELECT ON app.approvals, app.tenant_memberships TO schemadrift_approval_transition;
GRANT UPDATE (
  decision, decided_by, decided_at,
  execution_status, execution_attempts, execution_lease_expires_at,
  execution_started_at, execution_completed_at, last_error_code,
  external_resource_id, external_resource_url, external_result
) ON app.approvals TO schemadrift_approval_transition;

-- No implicit grants on future tables. Add RLS and explicit grants in the same migration.
ALTER DEFAULT PRIVILEGES FOR ROLE schemadrift_migrator IN SCHEMA app
  REVOKE ALL ON TABLES FROM schemadrift_app;
ALTER DEFAULT PRIVILEGES FOR ROLE schemadrift_migrator IN SCHEMA app
  REVOKE ALL ON TABLES FROM schemadrift_audit_writer;
ALTER DEFAULT PRIVILEGES FOR ROLE schemadrift_migrator IN SCHEMA app
  REVOKE ALL ON TABLES FROM schemadrift_approval_worker, schemadrift_approval_transition;

-- Approval transitions are exposed as narrowly scoped functions, not raw UPDATE.
-- The external-action worker functions below are deliberately restricted to
-- Tier-3 GitHub draft PR actions; Tier-2 sandbox actions use separate controls.
-- The migration operator temporarily grants membership so these functions are
-- created with schemadrift_approval_transition as their owner.
GRANT schemadrift_approval_transition TO schemadrift_migrator;
GRANT CREATE ON SCHEMA app TO schemadrift_approval_transition;
SET ROLE schemadrift_approval_transition;

CREATE FUNCTION app.decide_approval(
  p_approval_id uuid,
  p_action_hash bytea,
  p_decision text
) RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, app
AS $function$
DECLARE
  v_tenant_id uuid := NULLIF(current_setting('app.tenant_id', true), '')::uuid;
  v_actor_id uuid := NULLIF(current_setting('app.actor_id', true), '')::uuid;
  v_tier smallint;
  v_requested_by uuid;
BEGIN
  IF v_tenant_id IS NULL OR v_actor_id IS NULL
     OR (p_decision IS DISTINCT FROM 'approved' AND p_decision IS DISTINCT FROM 'rejected') THEN
    RETURN false;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM app.tenant_memberships AS m
    WHERE m.tenant_id = v_tenant_id
      AND m.user_id = v_actor_id
      AND m.status = 'active'
      AND m.role IN ('owner', 'approver')
  ) THEN
    RETURN false;
  END IF;

  SELECT a.tier, a.requested_by
    INTO v_tier, v_requested_by
  FROM app.approvals AS a
  WHERE a.tenant_id = v_tenant_id
    AND a.id = p_approval_id
    AND a.action_hash = p_action_hash
    AND a.decision = 'pending'
    AND a.expires_at > clock_timestamp();

  IF NOT FOUND THEN
    RETURN false;
  END IF;
  IF v_tier = 3 AND (
      v_requested_by = v_actor_id
      OR current_setting('app.step_up_verified', true) IS DISTINCT FROM 'true'
  ) THEN
    RETURN false;
  END IF;

  UPDATE app.approvals
  SET decision = p_decision,
      decided_by = v_actor_id,
      decided_at = clock_timestamp()
  WHERE tenant_id = v_tenant_id
    AND id = p_approval_id
    AND action_hash = p_action_hash
    AND decision = 'pending'
    AND expires_at > clock_timestamp();
  RETURN FOUND;
END
$function$;

CREATE FUNCTION app.claim_approved_action(
  p_approval_id uuid,
  p_action_hash bytea,
  p_lease_seconds integer
) RETURNS TABLE (
  approval_id uuid,
  action_type text,
  tier smallint,
  action_payload jsonb,
  action_hash bytea,
  idempotency_key text
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, app
AS $function$
DECLARE
  v_tenant_id uuid := NULLIF(current_setting('app.tenant_id', true), '')::uuid;
BEGIN
  IF v_tenant_id IS NULL OR p_lease_seconds IS NULL OR p_lease_seconds NOT BETWEEN 1 AND 300 THEN
    RETURN;
  END IF;

  RETURN QUERY
  UPDATE app.approvals AS a
  SET execution_status = 'in_progress',
      execution_attempts = a.execution_attempts + 1,
      execution_lease_expires_at = clock_timestamp() + make_interval(secs => p_lease_seconds),
      execution_started_at = COALESCE(a.execution_started_at, clock_timestamp())
  WHERE a.tenant_id = v_tenant_id
    AND a.id = p_approval_id
    AND a.action_hash = p_action_hash
    AND a.decision = 'approved'
    AND a.expires_at > clock_timestamp()
    AND a.execution_status = 'not_started'
    AND a.tier = 3
    AND a.action_type = 'github_draft_pr'
  RETURNING a.id, a.action_type, a.tier, a.action_payload, a.action_hash, a.idempotency_key;
END
$function$;

CREATE FUNCTION app.finish_approved_action(
  p_approval_id uuid,
  p_action_hash bytea,
  p_execution_status text,
  p_last_error_code text DEFAULT NULL,
  p_external_resource_id text DEFAULT NULL,
  p_external_resource_url text DEFAULT NULL,
  p_external_result jsonb DEFAULT NULL
) RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, app
AS $function$
DECLARE
  v_tenant_id uuid := NULLIF(current_setting('app.tenant_id', true), '')::uuid;
BEGIN
  IF v_tenant_id IS NULL OR p_execution_status NOT IN ('succeeded', 'uncertain', 'failed')
     OR p_execution_status IS NULL THEN
    RETURN false;
  END IF;
  IF p_external_result IS NOT NULL AND octet_length(p_external_result::text) > 65536 THEN
    RETURN false;
  END IF;

  UPDATE app.approvals
  SET execution_status = p_execution_status,
      execution_lease_expires_at = NULL,
      execution_completed_at = clock_timestamp(),
      last_error_code = p_last_error_code,
      external_resource_id = p_external_resource_id,
      external_resource_url = p_external_resource_url,
      external_result = p_external_result
  WHERE tenant_id = v_tenant_id
    AND id = p_approval_id
    AND action_hash = p_action_hash
    AND decision = 'approved'
    AND execution_status = 'in_progress'
    AND tier = 3
    AND action_type = 'github_draft_pr';
  RETURN FOUND;
END
$function$;

RESET ROLE;
REVOKE CREATE ON SCHEMA app FROM schemadrift_approval_transition;
REVOKE schemadrift_approval_transition FROM schemadrift_migrator;
REVOKE ALL ON FUNCTION app.decide_approval(uuid, bytea, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.claim_approved_action(uuid, bytea, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.finish_approved_action(uuid, bytea, text, text, text, text, jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.decide_approval(uuid, bytea, text) TO schemadrift_app;
GRANT EXECUTE ON FUNCTION app.claim_approved_action(uuid, bytea, integer) TO schemadrift_approval_worker;
GRANT EXECUTE ON FUNCTION app.finish_approved_action(uuid, bytea, text, text, text, text, jsonb) TO schemadrift_approval_worker;
```

The `decide_approval` function reads `app.tenant_id` and `app.actor_id` set by verified API middleware. Tier-3 approval additionally requires `app.step_up_verified='true'` and a different approver from the requester. The worker role receives no direct table grants; it consumes a signed job envelope scoped to tenant, approval, action hash, and expiry, then can claim/finish only an approved, matching action through the fixed functions. An `uncertain` action cannot be claimed again; reconciliation must prove no side effect occurred and create a new approval before another attempt. These functions execute under a NOLOGIN owner with RLS enabled, stable `search_path`, no dynamic SQL, and no `BYPASSRLS`.

### 5.7 Tenant RLS policies

Every tenant-owned table has a `tenant_id` column. The complete MVP list is: `tenant_memberships`, `projects`, `database_connection_profiles`, `repository_snapshots`, `repository_files`, `repository_symbols`, `runbook_documents`, `runbook_passages`, `analysis_runs`, `analysis_artifacts`, `evidence`, `findings`, `finding_evidence`, `sandbox_runs`, `migration_proposals`, `approvals`, `tool_invocations`, and `audit_events`.

Apply `ENABLE`, `FORCE`, and a unique tenant policy to **every** table in that list. The following migration block spells out the exact table list and applies identical `USING` and `WITH CHECK` logic to each one:

```sql
DO $$
DECLARE
  table_name text;
  policy_name text;
  tenant_tables text[] := ARRAY[
    'tenant_memberships',
    'projects',
    'database_connection_profiles',
    'repository_snapshots',
    'repository_files',
    'repository_symbols',
    'runbook_documents',
    'runbook_passages',
    'analysis_runs',
    'analysis_artifacts',
    'evidence',
    'findings',
    'finding_evidence',
    'sandbox_runs',
    'migration_proposals',
    'approvals',
    'tool_invocations',
    'audit_events'
  ];
BEGIN
  FOREACH table_name IN ARRAY tenant_tables LOOP
    policy_name := table_name || '_tenant_isolation';
    EXECUTE format('ALTER TABLE app.%I ENABLE ROW LEVEL SECURITY', table_name);
    EXECUTE format('ALTER TABLE app.%I FORCE ROW LEVEL SECURITY', table_name);
    EXECUTE format(
      'CREATE POLICY %I ON app.%I USING (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid) WITH CHECK (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid)',
      policy_name, table_name
    );
  END LOOP;
END $$;
```

This migration must fail if any listed table is missing or lacks `tenant_id`. A CI schema audit must compare the actual tenant-owned table set with this allowlist; newly added tenant tables without RLS fail the build.

The API must establish tenant context without first querying the globally scoped identity tables directly. Use one narrow membership resolver function; the only role with `BYPASSRLS` is a `NOLOGIN` function owner with SELECT on exactly `tenants`, `users`, and `tenant_memberships`:

```sql
GRANT SELECT ON app.tenants, app.users, app.tenant_memberships TO schemadrift_membership_resolver;
-- Temporarily grant the migration role membership so the function is created
-- with the restricted capability role as owner, not with the migrator as owner.
GRANT schemadrift_membership_resolver TO schemadrift_migrator;
GRANT CREATE ON SCHEMA app TO schemadrift_membership_resolver;
SET ROLE schemadrift_membership_resolver;

CREATE FUNCTION app.resolve_active_membership(
  p_tenant_id uuid,
  p_oidc_issuer text,
  p_oidc_subject text
)
RETURNS TABLE (user_id uuid, tenant_role text)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, app
AS $function$
  SELECT u.id, m.role
  FROM app.users AS u
  JOIN app.tenant_memberships AS m ON m.user_id = u.id
  JOIN app.tenants AS t ON t.id = m.tenant_id
  WHERE m.tenant_id = p_tenant_id
    AND u.oidc_issuer = p_oidc_issuer
    AND u.oidc_subject = p_oidc_subject
    AND m.status = 'active'
    AND t.status = 'active'
$function$;

RESET ROLE;
REVOKE CREATE ON SCHEMA app FROM schemadrift_membership_resolver;
REVOKE schemadrift_membership_resolver FROM schemadrift_migrator;
REVOKE ALL ON FUNCTION app.resolve_active_membership(uuid, text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.resolve_active_membership(uuid, text, text) TO schemadrift_app;
```

The API passes only `iss` and `sub` from a cryptographically verified OIDC token plus the requested tenant selector. The function returns only the matched user UUID and active tenant role; it does not return user profile data. The API then sets `app.tenant_id` and `app.actor_id` transaction-locally and performs ordinary tenant-scoped repository operations. The BYPASSRLS role has no login, cannot write, is not granted to the app role, has SELECT only on the three identity tables, and owns only this fixed function; tests must prove there are no other executable functions owned by it, no additional table grants, and no role memberships after migration. Human membership administration is operator-mediated in MVP.

The API opens a transaction and sets context with a bound parameter before repository operations:

```sql
SELECT set_config('app.tenant_id', $1, true);
SELECT set_config('app.actor_id', $2, true);
-- Set to 'true' only when the authenticated request passed the Tier-3 step-up check.
SELECT set_config('app.step_up_verified', $3, true);
```

The API first resolves an active membership from the verified OIDC issuer/subject, then sets tenant and actor context from the resolver result. `app.step_up_verified` is set only by trusted middleware after the provider-backed step-up check; client-supplied values are ignored. The `true` argument makes each setting transaction-local. The connection pool must not reuse tenant context outside the transaction. A missing/empty setting results in no visible tenant rows. Application repositories must also add explicit tenant filters; RLS does not replace application authorization. Ordinary runtime roles are not table owners, are not superusers, and do not have `BYPASSRLS`. The sole exception is the non-login membership-resolver capability role, which has SELECT on only the three identity tables and owns only the reviewed fixed function above. Because a custom PostgreSQL GUC can be set by a role with access to the session, this design does not claim that RLS alone protects against a fully compromised application credential that can issue arbitrary SQL. The application must never expose arbitrary SQL and must enforce authorization before setting tenant context. Higher-assurance deployments can move to per-tenant database roles/credentials or isolated databases.

`app.tenants` and `app.users` are global identity roots and are not protected by tenant RLS. The regular app role has no direct privileges on either table; the only runtime path is the narrow membership resolver function. The app role has no DELETE privilege on tenant tables. Approval decision and execution columns are writable only through fixed SECURITY DEFINER transition functions; the worker login has EXECUTE-only access to claim/finish functions. They must not be directly exposed through generic CRUD endpoints. Initial tenant and first-owner provisioning is operator-mediated through a reviewed seed/provisioning command; there is no public endpoint that can mint arbitrary tenants or owner memberships in MVP.

Audit insertions use a dedicated application service that can INSERT but not UPDATE/DELETE/TRUNCATE `audit_events`. Read access is separately scoped to tenant audit queries.

### 5.8 LangGraph checkpoint RLS

Use LangGraph's PostgreSQL checkpointer, isolated in `agent_state`, behind a `TenantAwareCheckpointer` adapter. Encode `thread_id` as `<tenant_uuid>:<analysis_uuid>` and authorize the analysis before every `get`, `list`, `put`, `put_writes`, or resume operation. Set `app.tenant_id` transaction-locally on the checkpointer connection. Add RLS to checkpoint rows using the tenant prefix:

```sql
-- Adapt the policy names/table qualification to the exact pinned saver migration.
-- The adapter's compatibility test must fail at startup if a saver table lacks thread_id.
ALTER TABLE agent_state.checkpoints ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_state.checkpoints FORCE ROW LEVEL SECURITY;
CREATE POLICY checkpoints_tenant_isolation ON agent_state.checkpoints
  USING (split_part(thread_id, ':', 1) = current_setting('app.tenant_id', true))
  WITH CHECK (split_part(thread_id, ':', 1) = current_setting('app.tenant_id', true));

ALTER TABLE agent_state.checkpoint_blobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_state.checkpoint_blobs FORCE ROW LEVEL SECURITY;
CREATE POLICY checkpoint_blobs_tenant_isolation ON agent_state.checkpoint_blobs
  USING (split_part(thread_id, ':', 1) = current_setting('app.tenant_id', true))
  WITH CHECK (split_part(thread_id, ':', 1) = current_setting('app.tenant_id', true));

ALTER TABLE agent_state.checkpoint_writes ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_state.checkpoint_writes FORCE ROW LEVEL SECURITY;
CREATE POLICY checkpoint_writes_tenant_isolation ON agent_state.checkpoint_writes
  USING (split_part(thread_id, ':', 1) = current_setting('app.tenant_id', true))
  WITH CHECK (split_part(thread_id, ':', 1) = current_setting('app.tenant_id', true));
```

The migration metadata table contains no tenant-specific graph payload and is writable only by the schema migration role. Pin the checkpoint package and test the exact schema/column names in CI; an upstream schema change must fail closed rather than bypass RLS. The checkpoint adapter is a security-critical component and requires tenant-leakage integration tests.

### 5.9 Foreign keys and deletion policy

- Tenant deletion is soft-delete first. In MVP, hard purge is operator-mediated after export, legal-hold, pending-approval, and dependency checks; no application-facing purge endpoint or automated purge-worker role is provisioned. Any future automated purge worker needs a separate ADR, narrow capability functions, and tenant-scoped destructive tests.
- Project/profile/repository deletion is `RESTRICT` while an analysis references it; mark profiles revoked and snapshots archived instead of cascading historical facts.
- Analysis-owned artifacts, evidence, findings, and proposals may cascade only during an explicitly authorized operator-mediated purge of the full analysis after retention. Audit events are preserved according to policy and never silently cascaded with ordinary project deletion.
- User identities are not deleted while memberships or audit events reference them; anonymize display/PII fields under retention policy.
- Cross-tenant resource references are prevented by composite `(tenant_id,id)` foreign keys. Human actor columns also reference `(tenant_id,user_id)` in `tenant_memberships`, so an actor UUID from another tenant cannot be attached to a tenant-owned record. System-worker events use a null `actor_id` plus a service-identity field in hashed metadata; service identities are not represented as human memberships.

## 6. MCP server design

### 6.1 Transport and authentication

Use Streamable HTTP for remote MCP deployment. Local development may use a private loopback transport, but never expose STDIO/HTTP MCP to an untrusted network. Authenticate the FastAPI/agent service using OAuth 2.1/OIDC-compatible access tokens with issuer, audience/resource, expiry, signature, and scope validation. Do not pass a user's provider token through to a database or arbitrary tool. Exchange it for a narrowly scoped service token where needed.

Claims required for a tool call: `sub` (actor/service), `tenant_id`, `analysis_id`, `aud`, `scope`, `exp`, `jti`, and `tool_policy_version`. Tenant/analysis ownership is revalidated from the application database; claims alone are not proof of resource ownership.

### 6.2 Scope matrix

| Tool capability | Required scope | Credential |
|---|---|---|
| Migration parse | `migration:parse` | No target DB credential |
| Catalog inspect | `db:catalog:read` | Dedicated read-only profile credential |
| Stats inspect | `db:stats:read` | Read-only role; grant only necessary view privileges |
| Repository search | `repo:contents:read` | GitHub App installation token with read-only contents |
| Runbook search | `runbook:read` | Tenant-scoped index service identity |
| Sandbox execution | `sandbox:create`, `sandbox:execute` | One-run sandbox capability; no production credential |
| GitHub draft write | `github:pull_request:write` | GitHub App installation token; only after Tier-3 approval |

No scope for production DDL exists. The MCP registry must not expose hidden, disabled, or development-only tools in production.

### 6.3 Tool pinning and poisoning defense

- Store tool name, JSON Schema, normalized description, version, tier, auth scope and SHA-256 hash in a reviewed registry file committed to the repository.
- Compute hash at build and startup; compare with a release-signed manifest. If a tool description/schema differs without a reviewed registry update, do not register it.
- The planner receives only a server-curated registry subset for the current analysis. It cannot dynamically discover arbitrary external MCP servers.
- Tool output is marked as untrusted data and validated against a versioned response schema, maximum bytes/rows, tenant ID, analysis ID, source identity and expected status.
- MCP prompt/resource content from external servers is not accepted as instruction. No external MCP registry is enabled in MVP.

### 6.4 Sandbox isolation

Sandbox containers run non-root, with read-only root FS, no Docker socket, no host PID/network namespace, no privileged mode, dropped Linux capabilities, seccomp/AppArmor profile, memory/CPU/PID/time quotas, bounded temp storage, and no route to production networks or metadata endpoints. Network is disabled by default. Only a one-run internal control channel may be opened; no outbound internet.

The sandbox runner accepts typed migration statement plans and a fixed fixture identifier, not arbitrary shell commands. It never mounts the host repository or production secrets. It receives a short-lived signed capability scoped to one `tenant_id`, `analysis_id`, `sandbox_run_id`, and expiry.

## 7. LangGraph state and durable approvals

### 7.1 Typed state

```python
from typing import Literal, NotRequired, TypedDict

# JSON values are used only for vendor/database-owned plan trees; they are not
# treated as executable instructions or trusted domain facts.
type JsonScalar = str | int | float | bool | None
type JsonValue = JsonScalar | list[JsonValue] | dict[str, JsonValue]
type JsonObject = dict[str, JsonValue]

class DatabaseObjectRef(TypedDict):
    schema_name: str
    relation_name: str
    column_name: NotRequired[str]
    object_kind: Literal["table", "view", "materialized_view", "index", "constraint", "sequence", "function", "type", "trigger", "unknown"]

class ParseSummary(TypedDict):
    parser_name: str
    parser_version: str
    grammar_major: int
    statement_count: int
    supported_statement_count: int
    unsupported_statement_count: int
    status: Literal["complete", "partial", "unsupported", "invalid"]
    affected_objects: list[DatabaseObjectRef]
    warning_codes: list[str]

class InspectionTask(TypedDict):
    task_id: str
    tool_name: Literal[
        "inspect_schema_catalog",
        "inspect_query_statistics",
        "search_repository_references",
        "search_migration_runbooks",
    ]
    purpose_code: str
    object_refs: list[DatabaseObjectRef]
    status: Literal["pending", "running", "succeeded", "partial", "failed", "skipped"]
    attempt_count: int

class EvidenceRef(TypedDict):
    evidence_id: str
    evidence_type: Literal[
        "migration_ast", "catalog", "query_stat", "activity_snapshot",
        "repository_reference", "runbook", "sandbox_plan", "rule_calculation",
    ]
    source_hash: str
    observed_at: str
    validity: Literal["valid", "partial", "stale", "conflicted", "invalid"]

class FindingSummary(TypedDict):
    finding_id: str
    rule_id: str
    severity: Literal["critical", "high", "medium", "low", "info"]
    confidence: Literal["high", "medium", "low", "unknown"]
    status: Literal["confirmed", "likely", "unknown", "not_applicable"]
    affected_objects: list[DatabaseObjectRef]
    evidence_ids: list[str]

class ProposalSummary(TypedDict):
    proposal_id: str
    version: int
    content_hash: str
    strategy: Literal["expand_contract", "direct_with_controls", "no_change", "manual_review"]
    validation_status: Literal["not_run", "passed", "partial", "failed"]

class ToolAttempt(TypedDict):
    tool_name: str
    attempt: int
    status: Literal["succeeded", "partial", "rejected", "failed", "timed_out"]
    input_hash: str
    output_hash: NotRequired[str]
    error_code: NotRequired[str]

class SchemaDriftState(TypedDict):
    tenant_id: str
    actor_id: str
    analysis_id: str
    database_profile_id: str
    repository_snapshot_id: NotRequired[str]
    migration_artifact_id: str
    source_commit_sha: NotRequired[str]
    postgres_server_version: NotRequired[str]
    parse_summary: ParseSummary
    inspection_plan: list[InspectionTask]
    evidence_refs: list[EvidenceRef]
    findings: list[FindingSummary]
    proposal: NotRequired[ProposalSummary]
    sandbox_run_id: NotRequired[str]
    approval_id: NotRequired[str]
    tool_attempts: list[ToolAttempt]
    reflection_count: int
    tool_call_count: int
    model_call_count: int
    status: Literal["running", "partial", "awaiting_approval", "complete", "failed", "cancelled"]
    error_codes: list[str]
    report_hash: NotRequired[str]
```

Do not keep raw DSNs, API keys, bearer tokens, full raw query logs, or unbounded repository contents in graph state. Store artifact references and evidence IDs instead. State reducers must be deterministic and append-only for evidence/attempts.

### 7.2 Checkpoint strategy

Use `langgraph-checkpoint-postgres` with an async saver and a tenant-aware connection adapter. `thread_id` is `<tenant_uuid>:<analysis_uuid>`; checkpoint namespace is a fixed application value, not user-controlled. Every graph start/resume first performs authorization and verifies the analysis row belongs to the tenant. Every checkpoint transaction sets tenant context locally. The `agent_state` schema has no public grants and RLS protects checkpoint rows by the tenant prefix.

The checkpoint stores graph execution state, not the canonical analysis report. The application tables remain authoritative for reports, findings and approvals. If a checkpoint and report disagree, do not auto-reconcile; mark the run as needing operator review.

### 7.3 Approval lifecycle

1. Graph creates an approval record with `decision='pending'`, canonical payload JSON, payload hash, action type/tier, expiry and idempotency key.
2. Graph invokes `interrupt()` with only the approval ID and safe UI summary. The checkpoint captures graph position.
3. Human decision endpoint checks tenant membership, approver role, step-up auth if Tier 3, expiry, action hash, and one-time state transition using compare-and-set (`WHERE decision='pending'`).
4. API stores approval decision and resumes the same thread with `Command(resume=...)`.
5. Graph re-reads the approval from the application DB, rechecks user/resource/provider permissions, recomputes payload hash, then calls the tool.
6. If the action hash changes, approval expires, access is revoked, or the external result is uncertain, no new side effect is sent without reconciliation/new approval.

The approval row doubles as a durable action outbox. After approval, a worker claims it with an atomic compare-and-set (`execution_status='not_started'` to `in_progress`) and a short lease. A crashed worker leaves an expired lease; the reconciler first checks the target system before any retry. For the GitHub draft PR action, use a deterministic head branch and an action marker in the draft body, search for an existing PR by repository/head/base/marker, and persist the external ID/URL. For sandbox resources, use the immutable `sandbox_run_id` as the resource label and reuse-or-destroy matching resources. A timeout after a possible side effect moves the action to `uncertain`, never directly back to `not_started`. Retries are allowed only after reconciliation proves that the side effect did not occur. Human approval does not expire into automatic execution; an expired approval is terminal.

**Restart example:** An analysis pauses on Monday. API/worker restarts. On Wednesday, an authorized approver opens the same pending approval, reviews the exact payload, and decides. The backend authorizes the analysis, loads the same tenant-prefixed checkpoint, resumes the graph, and executes only the still-valid approved action. If the approval has expired, the graph terminates without a side effect.

## 8. Model routing and fallback

Use a provider-neutral `ModelGateway` port. Configure `PRIMARY_MODEL_PROVIDER`, `PRIMARY_MODEL_ID`, `FALLBACK_MODEL_PROVIDER`, and `FALLBACK_MODEL_ID` per deployment. Pin the exact model IDs and provider pricing/retention configuration in the analysis run. Do not embed a mutable model name in domain code.

Fallback triggers:

- Primary provider timeout or connection failure after one bounded retry.
- Provider 5xx/rate-limit response after bounded backoff and if analysis deadline allows.
- Invalid structured output after one repair request; fallback is attempted only if remaining budget permits.
- Provider outage/circuit breaker open.

Do **not** fallback around: safety refusal, tenant policy/data-egress restriction, authorization failure, missing evidence, policy rejection, or a refusal caused by disallowed content. A refusal is a valid terminal model result; continue with deterministic report and mark explanation unavailable.

Before switching, persist graph state and model-call metadata. Pass only the same validated evidence references and output schema to the fallback. Record primary/fallback provider/model, latency, token usage, pricing snapshot, and reason. The fallback cannot bypass primary's tool authorization or increase token/tool budgets.

## 9. Algorithms and efficiency

- SQL parse: a PostgreSQL-aware AST adapter, selected by a compatibility spike against PostgreSQL 15–18 grammar fixtures; pin its package/build version and parser grammar. Parsing is O(n) in migration byte length, then build object dependency sets/maps. Regex is never a parser fallback.
- Catalog inspection: one bounded query per metadata category, filter by requested schemas/objects, cap rows. Avoid N+1 table/column queries.
- Symbol index: normalize unquoted identifiers with PostgreSQL folding rules while preserving quoted identifier case; map `(schema, relation, column)` to sorted file/line references. Lookup is approximately O(1 + k) per identifier after index build. Rank exact-symbol, AST-derived and lexical/heuristic matches separately; never merge them into one unlabelled confidence score.
- Text retrieval: PostgreSQL FTS/BM25 top-k with tenant and document-version filter; do not fetch entire runbooks into prompt. Query statistics are cumulative since `stats_reset`, with `dealloc`/reset status carried into coverage; `pg_stat_activity` and `pg_locks` are point-in-time snapshots, not historical workload windows.
- Dependency graph: adjacency lists; traverse in O(V + E), cap traversal depth and result count.
- Evidence correlation: hash keys and indexed maps rather than repeated nested list scans; bounded top-k by relevance and source quality.
- Plan diff: normalize JSON EXPLAIN fields into a structural fingerprint; compare node type, relation, index, estimated rows, startup/total cost and relevant predicates. Do not interpret planner cost as wall-clock milliseconds.
- UI: paginate findings/evidence; do not render huge SQL files or all trace events at once.

## 10. Failure and recovery

- All network calls have connect/read/total timeouts and cancellation.
- Use circuit breakers for target DB, GitHub and model provider. A breaker-open state returns partial result quickly.
- Never retry non-idempotent external actions until idempotency reconciliation confirms no prior result.
- Sandbox resources have tags with tenant/analysis/run ID and TTL; a separate reaper removes expired resources even if worker crashes.
- Every failure is a typed domain error; raw infrastructure exception text is not returned to the browser.
- A partial run can be viewed and resumed only if its checkpoint, source snapshots and authorization are still valid.

## 11. External source references

- PostgreSQL 18/19 versioning and five-year major-version support: https://www.postgresql.org/support/versioning/
- `EXPLAIN` / `ANALYZE` behavior: https://www.postgresql.org/docs/18/sql-explain.html
- Row security policy behavior and owner/BYPASSRLS caveats: https://www.postgresql.org/docs/18/ddl-rowsecurity.html
- `pg_stat_statements` preload, extension, and statistics semantics: https://www.postgresql.org/docs/18/pgstatstatements.html
- PostgreSQL explicit lock modes: https://www.postgresql.org/docs/18/explicit-locking.html
- `CREATE INDEX CONCURRENTLY` behavior: https://www.postgresql.org/docs/18/sql-createindex.html
- LangGraph persistence: https://docs.langchain.com/oss/python/langgraph/persistence
- MCP authorization: https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization
