-- Projects, read-only connection profiles and immutable repository snapshots
-- (architecture.md §5.3). secret_ref is a pointer, never a DSN.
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
