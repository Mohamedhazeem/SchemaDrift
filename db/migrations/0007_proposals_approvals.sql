-- Versioned proposals, disposable sandbox runs and approval outbox
-- (architecture.md §5.5 and §7.3).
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
