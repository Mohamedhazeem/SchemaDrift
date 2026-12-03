-- Reviewed role and schema baseline (architecture.md §5.1).
-- Idempotent: safe when Compose already provisioned db/roles/00_app_roles.sql.
DO $roles$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'schemadrift_migrator') THEN
    CREATE ROLE schemadrift_migrator NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'schemadrift_app') THEN
    CREATE ROLE schemadrift_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'schemadrift_checkpoint') THEN
    CREATE ROLE schemadrift_checkpoint LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'schemadrift_audit_writer') THEN
    CREATE ROLE schemadrift_audit_writer LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'schemadrift_approval_worker') THEN
    CREATE ROLE schemadrift_approval_worker LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'schemadrift_approval_transition') THEN
    CREATE ROLE schemadrift_approval_transition NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'schemadrift_membership_resolver') THEN
    CREATE ROLE schemadrift_membership_resolver NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT BYPASSRLS;
  END IF;
END
$roles$;

CREATE SCHEMA IF NOT EXISTS app AUTHORIZATION schemadrift_migrator;
CREATE SCHEMA IF NOT EXISTS agent_state AUTHORIZATION schemadrift_migrator;

REVOKE ALL ON SCHEMA app, agent_state FROM PUBLIC;

GRANT USAGE ON SCHEMA app TO schemadrift_app, schemadrift_audit_writer,
  schemadrift_approval_worker, schemadrift_approval_transition,
  schemadrift_membership_resolver;
GRANT USAGE ON SCHEMA agent_state TO schemadrift_checkpoint;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA agent_state
  TO schemadrift_checkpoint;
ALTER DEFAULT PRIVILEGES FOR ROLE schemadrift_migrator IN SCHEMA agent_state
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO schemadrift_checkpoint;
