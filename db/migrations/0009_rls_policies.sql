-- Tenant RLS over the complete MVP tenant-owned table list (architecture.md §5.7).
-- Explicit statements keep the allowlist auditable by static CI checks.
ALTER TABLE app.tenant_memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.tenant_memberships FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_memberships_tenant_isolation ON app.tenant_memberships
  USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app.projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.projects FORCE ROW LEVEL SECURITY;
CREATE POLICY projects_tenant_isolation ON app.projects
  USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app.database_connection_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.database_connection_profiles FORCE ROW LEVEL SECURITY;
CREATE POLICY database_connection_profiles_tenant_isolation ON app.database_connection_profiles
  USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app.repository_snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.repository_snapshots FORCE ROW LEVEL SECURITY;
CREATE POLICY repository_snapshots_tenant_isolation ON app.repository_snapshots
  USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app.repository_files ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.repository_files FORCE ROW LEVEL SECURITY;
CREATE POLICY repository_files_tenant_isolation ON app.repository_files
  USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app.repository_symbols ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.repository_symbols FORCE ROW LEVEL SECURITY;
CREATE POLICY repository_symbols_tenant_isolation ON app.repository_symbols
  USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app.runbook_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.runbook_documents FORCE ROW LEVEL SECURITY;
CREATE POLICY runbook_documents_tenant_isolation ON app.runbook_documents
  USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app.runbook_passages ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.runbook_passages FORCE ROW LEVEL SECURITY;
CREATE POLICY runbook_passages_tenant_isolation ON app.runbook_passages
  USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app.analysis_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.analysis_runs FORCE ROW LEVEL SECURITY;
CREATE POLICY analysis_runs_tenant_isolation ON app.analysis_runs
  USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app.analysis_artifacts ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.analysis_artifacts FORCE ROW LEVEL SECURITY;
CREATE POLICY analysis_artifacts_tenant_isolation ON app.analysis_artifacts
  USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app.evidence ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.evidence FORCE ROW LEVEL SECURITY;
CREATE POLICY evidence_tenant_isolation ON app.evidence
  USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app.findings ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.findings FORCE ROW LEVEL SECURITY;
CREATE POLICY findings_tenant_isolation ON app.findings
  USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app.finding_evidence ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.finding_evidence FORCE ROW LEVEL SECURITY;
CREATE POLICY finding_evidence_tenant_isolation ON app.finding_evidence
  USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app.sandbox_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.sandbox_runs FORCE ROW LEVEL SECURITY;
CREATE POLICY sandbox_runs_tenant_isolation ON app.sandbox_runs
  USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app.migration_proposals ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.migration_proposals FORCE ROW LEVEL SECURITY;
CREATE POLICY migration_proposals_tenant_isolation ON app.migration_proposals
  USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app.approvals ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.approvals FORCE ROW LEVEL SECURITY;
CREATE POLICY approvals_tenant_isolation ON app.approvals
  USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app.tool_invocations ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.tool_invocations FORCE ROW LEVEL SECURITY;
CREATE POLICY tool_invocations_tenant_isolation ON app.tool_invocations
  USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE app.audit_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.audit_events FORCE ROW LEVEL SECURITY;
CREATE POLICY audit_events_tenant_isolation ON app.audit_events
  USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
