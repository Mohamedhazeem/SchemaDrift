-- Constrained sandbox role for disposable candidate-DDL validation (T109, FR-030).
-- The sandbox role is provisioned only inside the disposable sandbox database. It is
-- NOLOGIN, least-privilege, and cannot change roles/permissions, install extensions,
-- or reach the network/filesystem. Idempotent.
DO $roles$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'schemadrift_sandbox') THEN
    CREATE ROLE schemadrift_sandbox NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
  END IF;
END
$roles$;

CREATE SCHEMA IF NOT EXISTS sandbox AUTHORIZATION schemadrift_migrator;
REVOKE ALL ON SCHEMA sandbox FROM PUBLIC;
GRANT USAGE ON SCHEMA sandbox TO schemadrift_sandbox;