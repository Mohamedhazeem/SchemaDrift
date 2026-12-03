-- Full-fidelity finding persistence (W09).
-- Store evidence_ids and unresolved_assumptions directly on app.findings so the
-- Postgres read path reconstructs the exact finding (no lossy [] fallback).
-- Additive and back-compatible: existing rows default to empty lists.
ALTER TABLE app.findings
  ADD COLUMN evidence_ids jsonb NOT NULL DEFAULT '[]'::jsonb,
  ADD COLUMN unresolved_assumptions jsonb NOT NULL DEFAULT '[]'::jsonb;