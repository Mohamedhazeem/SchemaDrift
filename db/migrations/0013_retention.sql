-- Retention purge support tables and least-privilege purge role (T110, FR-045, ADR-0001).
-- The operator-mediated purge job (scripts/ci/purge_retention.py) operates on these
-- tables. All are tenant-owned with RLS. The purge role is LOGIN, least-privilege,
-- NOBYPASSRLS, and can only read legal holds/exports and delete retention rows plus
-- append audit events. Idempotent.
DO $roles$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'schemadrift_purge') THEN
    CREATE ROLE schemadrift_purge LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
  END IF;
END
$roles$;

CREATE TABLE IF NOT EXISTS app.retention_rows (
  tenant_id uuid NOT NULL REFERENCES app.tenants(id) ON DELETE RESTRICT,
  row_id uuid NOT NULL,
  content bytea NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, row_id)
);

CREATE TABLE IF NOT EXISTS app.legal_holds (
  tenant_id uuid NOT NULL REFERENCES app.tenants(id) ON DELETE RESTRICT,
  id uuid NOT NULL,
  reason text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, id)
);

CREATE TABLE IF NOT EXISTS app.data_exports (
  tenant_id uuid NOT NULL REFERENCES app.tenants(id) ON DELETE RESTRICT,
  id uuid NOT NULL,
  complete boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, id)
);

ALTER TABLE app.retention_rows ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.retention_rows FORCE ROW LEVEL SECURITY;
CREATE POLICY retention_rows_tenant_isolation ON app.retention_rows
  USING (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);

ALTER TABLE app.legal_holds ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.legal_holds FORCE ROW LEVEL SECURITY;
CREATE POLICY legal_holds_tenant_isolation ON app.legal_holds
  USING (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);

ALTER TABLE app.data_exports ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.data_exports FORCE ROW LEVEL SECURITY;
CREATE POLICY data_exports_tenant_isolation ON app.data_exports
  USING (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);

GRANT USAGE ON SCHEMA app TO schemadrift_purge;
GRANT SELECT, DELETE ON app.retention_rows TO schemadrift_purge;
GRANT SELECT ON app.legal_holds, app.data_exports TO schemadrift_purge;
GRANT SELECT, INSERT ON app.audit_events TO schemadrift_purge;