-- Immutable analysis version binding (T101, FR-003, US1-AS1).
-- Binds runbook index version, database profile revision, and source commit to
-- the immutable analysis record. Additive and nullable: existing rows are valid.
ALTER TABLE app.analysis_runs
  ADD COLUMN runbook_index_version text,
  ADD COLUMN database_profile_revision integer,
  ADD COLUMN source_commit text;