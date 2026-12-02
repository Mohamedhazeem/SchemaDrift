-- Analysis aggregate, append-only evidence and findings (architecture.md §5.4).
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
