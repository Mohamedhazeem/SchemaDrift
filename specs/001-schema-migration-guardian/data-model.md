# Phase 1 Data Model: PostgreSQL Migration Risk Analysis

**Feature**: 001-schema-migration-guardian | **Date**: 2026-12-02

Logical entities and rules derived from `spec.md` and `docs/architecture.md` §4–§5.
Physical DDL is authoritative in `docs/architecture.md`; this file is the reviewable
model. All tenant-owned tables carry `tenant_id` and RLS (`ENABLE`+`FORCE`).

## Identity and tenancy

### Tenant
- `id` (uuid, PK), `slug` (unique), `display_name`, `status` ∈ {active, suspended, deleted}.
- Global identity root; not tenant-scoped; no direct app-role access.

### User
- `id` (uuid, PK), `oidc_issuer`, `oidc_subject` (unique together), `email_hash`, `display_name`.
- Global identity root; resolved only via the membership-resolver function.

### TenantMembership
- `(tenant_id, user_id)` composite PK; `role` ∈ {owner, engineer, approver, auditor};
  `status` ∈ {active, invited, revoked}.
- Tenant-scoped and RLS-protected. Tenant context is set transaction-locally.

## Projects and connections

### Project
- `(tenant_id, id)` PK; `name` (unique per tenant), `status` ∈ {active, archived};
  composite FK `(tenant_id, created_by)` → membership.

### DatabaseConnectionProfile
- `(tenant_id, id)` PK; `target_environment` ∈ {local, development, staging,
  production_read_only}; `secret_ref` (secret-manager pointer, never a DSN);
  `allowed_host_fingerprint`, `expected_database_name`, `allowed_schemas text[]`,
  `tls_required`, `postgres_major_min`=15, `postgres_major_max`=18,
  `status` ∈ {active, revoked, unavailable}, `revision`.
- Validation: no raw credentials stored; read-only role verified before analysis.

### RepositorySnapshot
- `(tenant_id, id)` PK; `provider` ∈ {github_app, zip_upload, sample_fixture};
  `repository_key`, `commit_sha` (immutable), `index_version`, `file_count`,
  `total_bytes`, `ingest_status` ∈ {queued, ready, partial, failed}, `coverage jsonb`.
- Immutable once `ready`; re-run against a new commit creates a new snapshot.

### RepositoryFile / RepositorySymbol
- File: `path`, `language`, `content_hash`, `byte_size`, `redaction_state` ∈
  {clean, redacted, blocked, unknown}; unique `(snapshot, path)`.
- Symbol: `symbol_kind` ∈ {table, column, index, constraint, orm_field,
  sql_reference, unknown}, `normalized_symbol`, `line_start/end`, `match_engine`.
- Index: `(tenant_id, repository_snapshot_id, normalized_symbol)`.

### RunbookDocument / RunbookPassage
- Passage has a generated `tsvector` (`search_vector`) with a GIN index for BM25.

## Analysis core

### AnalysisRun (aggregate root)
- `(tenant_id, id)` PK; `project_id`, `database_profile_id`, `repository_snapshot_id`,
  `requested_by`, `migration_artifact_ref`, `migration_sha256`, `parser_version`,
  `rule_set_version`, `runbook_index_version`, `model_config_version`,
  `postgres_server_version`,
  `thread_id` = `<tenant_uuid>:<analysis_uuid>` (unique per tenant),
  `status` ∈ {queued, running, partial, complete, awaiting_approval, failed, cancelled},
  `error_code`, `coverage jsonb`.
- Immutable context; re-analysis creates a new `analysis_id`.

### AnalysisArtifact
- `artifact_kind` ∈ {migration_sql, repo_manifest, report_json, sandbox_log, plan_json};
  `object_ref`, `sha256`, `byte_size`, `content_type`, `redaction_state`.

### Migration
- `(tenant_id, id)` PK; `analysis_id` (FK), `content_ref` (object store), `sha256`,
  `byte_size`, `encoding`, `parse_diagnostics jsonb` (parser version, warnings).
- One-to-one with `AnalysisRun`; content is immutable.

### Report
- `(tenant_id, id)` PK; `analysis_id` (FK), `version` (>0), `report_json`,
  `content_hash`, `status` ∈ {complete, partial, failed, awaiting_approval, cancelled}.
- Persisted as an `AnalysisArtifact` (`report_json`); versioned per `AnalysisRun`.

### Evidence
- `evidence_type` ∈ {migration_ast, catalog, query_stat, activity_snapshot,
  repository_reference, runbook, sandbox_plan, rule_calculation};
  `source_ref jsonb`, `observed_at`, `source_version`, `content_hash`,
  `redacted_excerpt`, `structured_value jsonb`,
  `validity` ∈ {valid, partial, stale, conflicted, invalid}.
- Append-only; never mutated on retry.

### Finding
- `rule_id`, `rule_version`, `title`, `severity` ∈ {critical, high, medium, low, info},
  `confidence` ∈ {high, medium, low, unknown},
  `status` ∈ {confirmed, likely, unknown, not_applicable}, `summary`,
  `affected_objects jsonb`, `source_span jsonb`, `recommendation jsonb`,
  `reversibility` ∈ {reversible, forward_fix_only, backup_restore_required, unknown}.
- Linked to evidence via `finding_evidence` (relation ∈ {supports, contradicts, context}).

### MigrationProposal
- `(tenant_id, id)` PK; `version` (>0, unique per analysis), `proposal_json`,
  `content_hash`, `status` ∈ {draft, validated, rejected, superseded}.

### SandboxRun
- `fixture_id`, `postgres_image_digest`,
  `status` ∈ {queued, provisioning, running, succeeded, partial, failed, destroyed},
  `resource_limits jsonb` (default 2 CPU / 4 GB / 10 min wall-clock; outer TTL ≤ 1h),
  `environment_fingerprint`, `cleanup_deadline`, `destroyed_at`.

### Approval
- `action_type` ∈ {sandbox_create, sandbox_apply, save_proposal, github_draft_pr};
  `tier` ∈ {2, 3}; `action_payload`, `action_hash`, `requested_by`, `decided_by`,
  `decision` ∈ {pending, approved, rejected, expired, invalidated},
  `expires_at` (default now + 24h), `idempotency_key` (unique per tenant),
  `execution_status` ∈ {not_started, in_progress, succeeded, uncertain, failed}.
- Payload/hash/tier/idempotency are immutable to the app role; transitions only via
  fixed functions.

### ToolInvocation / AuditEvent
- Tool: `tool_name`, `tool_version`, `tool_description_hash`, `autonomy_tier` ∈ {1,2,3},
  `input_hash`, `output_hash`, `status` ∈ {started, succeeded, partial, rejected,
  failed, timed_out}, `duration_ms`, `approval_id`.
- Audit: append-only, per-tenant hash chain (`previous_event_hash`, `event_hash`);
  app/audit-writer roles have no UPDATE/DELETE/TRUNCATE.

## State transitions

- **AnalysisRun**: queued → running → {complete | partial | failed | awaiting_approval |
  cancelled}; awaiting_approval → running on resume; terminal states are final (new run
  for re-analysis).
- **Approval**: pending → {approved | rejected | expired | invalidated}; approved →
  in_progress → {succeeded | uncertain | failed}; `uncertain` is terminal and requires
  reconciliation before a new approval.
- **SandboxRun**: queued → provisioning → running → {succeeded | partial | failed} →
  destroyed (TTL enforced; reaper destroys orphans).

## Validation rules (cross-cutting)

- No value interpolation into SQL; identifiers allowlisted and quoted.
- Tenant predicates present in every repository query in addition to RLS.
- Findings MUST reference ≥1 evidence ID or be `unknown`; `unknown` never upgrades to
  `safe` without new evidence.
- Secrets/DSNs never stored in tables; `secret_ref` only.
- Retention: analyses/evidence/audit purged after 90 days by default (see `research.md` R9).