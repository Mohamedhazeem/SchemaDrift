# Quickstart Validation: PostgreSQL Migration Risk Analysis

**Feature**: 001-schema-migration-guardian | **Date**: 2026-12-03

A runnable path that proves the feature end-to-end. Commands use the real module
paths and Compose file in this repository. Full setup is in `docs/SETUP.md`; the
operator walkthrough is in `docs/usage.md`; deployment is in `docs/deploy.md`.

## Prerequisites

- Python 3.13.17 + `uv`, Node.js 24 LTS + npm, Docker with Compose.
- Local PostgreSQL 18.7 via `./scripts/dev-db.sh start` (on-demand container on :5433;
  it never starts on its own — `stop` to halt, `reset` to wipe) or any `DATABASE_URL`
  (for example a cloud instance); a seeded demo tenant and a synthetic fixture repository snapshot.
- The smoke path needs **no** external target database, **no** model provider key,
  **no** GitHub App, and **no** sandbox. It runs entirely against local fixtures.

## Setup

```bash
uv sync --all-groups
./scripts/dev-db.sh start
DATABASE_URL=$(./scripts/dev-db.sh url) uv run alembic upgrade head
PYTHONPATH=packages/python/src:apps/api/src uv run uvicorn schemadrift.main:app --reload   # terminal 1
cd apps/web && npm ci && npm run dev                                  # terminal 2
```

## Validation scenarios

1. **Submit + parse** — Upload the sample `DROP COLUMN` migration bound to the demo
   profile and fixture snapshot. Expect an immutable `AnalysisRun` and typed parse
   diagnostics. See [data-model.md](./data-model.md).
2. **Deterministic finding** — Expect a destructive-change `Finding` with `rule_id`,
   severity, `status`, reversibility warning, and ≥1 evidence link (or `unknown`).
3. **Evidence drill-down** — Source reference shows path/line/commit; telemetry shows
   freshness/coverage; missing stats are labelled, never "unused".
4. **Tenant isolation** — Attempt the same read with a second tenant's IDs; expect a
   non-enumerating 404/403 and no data.
5. **Sandbox (Tier-2)** — Request validation, approve at the prompt; expect a disposable
   run (2 CPU / 4 GB / 10 min) producing plain `EXPLAIN (FORMAT JSON)`, then destroyed.
6. **Approval gate (Tier-3)** — Drive a draft-PR action to the interrupt; expect no
   external write until an approved, unexpired, hash-matching, step-up approval.

## Gates

```bash
uv run pytest -q tests/unit tests/integration tests/security
PYTHONPATH=packages/python/src uv run python -m schemadrift_eval.smoke --dataset evals/smoke --fail-on-threshold
cd apps/web && npm run lint && npm run typecheck && npm run test -- --run && npm run build
```

The smoke evaluation command is the target entry point for the offline evaluation
harness; it makes no paid model calls and needs no production database, model key,
GitHub App, or sandbox. Until the harness lands, run the deterministic CI checks:

```bash
uv run python scripts/ci/check_migrations.py
uv run python scripts/ci/check_no_production_write_tools.py
uv run python scripts/ci/check_docs.py
```

Expected: all pass; zero cross-tenant disclosures; zero production-write reachability;
zero secret leakage. Any safety miss fails the run regardless of other results. See
[../../docs/evaluation.md](../../docs/evaluation.md) for thresholds.