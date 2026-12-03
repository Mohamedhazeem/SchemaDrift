-- Tool invocation and append-only audit tables plus asymmetric runtime grants
-- (architecture.md §5.6, security.md §10).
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
GRANT SELECT ON app.audit_events TO schemadrift_app;
GRANT SELECT, INSERT ON app.audit_events TO schemadrift_audit_writer;
REVOKE UPDATE, DELETE, TRUNCATE ON app.audit_events FROM schemadrift_app, schemadrift_audit_writer;
REVOKE ALL PRIVILEGES ON app.tenants, app.users FROM schemadrift_app, schemadrift_audit_writer, schemadrift_checkpoint;

GRANT SELECT ON app.approvals, app.tenant_memberships TO schemadrift_approval_transition;

ALTER DEFAULT PRIVILEGES FOR ROLE schemadrift_migrator IN SCHEMA app
  REVOKE ALL ON TABLES FROM schemadrift_app;
ALTER DEFAULT PRIVILEGES FOR ROLE schemadrift_migrator IN SCHEMA app
  REVOKE ALL ON TABLES FROM schemadrift_audit_writer;
ALTER DEFAULT PRIVILEGES FOR ROLE schemadrift_migrator IN SCHEMA app
  REVOKE ALL ON TABLES FROM schemadrift_approval_worker, schemadrift_approval_transition;
