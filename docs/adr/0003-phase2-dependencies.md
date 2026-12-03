# ADR-0003 — Phase 2 approved dependencies

- **Status:** Accepted
- **Date:** 2026-12-02
- **Decision owners:** Mohamedhazeem (project owner), Backend lead
- **Related spec/tasks:** tasks.md T013 (migration framework), T019 (OIDC auth), T020 (durable checkpointer); constitution.md §4, §9; AGENTS.md "no new dependency without approval and ADR"
- **Supersedes:** None

## Context

Phase 2 foundational tasks require a deterministic migration framework, cryptographic
OIDC signature verification, and durable LangGraph checkpoints. The committed baseline
(`pyproject.toml`, `uv.lock`) declared only FastAPI, Pydantic, LangGraph, MCP SDK and
Psycopg. Adding any direct dependency is a Tier-0 change-control event under
constitution.md §9 and requires explicit human approval plus an ADR before code is
written. Floating or transitive versions are prohibited by constitution.md §4: the lock
is authoritative and exact patch versions are committed.

The project owner granted approval on 2026-12-02 for exactly three new direct
dependencies, and for no other dependency, provider, network destination, permission,
model, database extension, or cost budget.

## Decision

Add exactly three new **direct** dependencies to `[project].dependencies`, each an exact
`==` pin resolved by `uv add --bounds exact`:

| Package | Exact pin | Purpose | Approved use boundary |
|---|---|---|---|
| `alembic==1.20.1` | exact | Operator-run migration framework that applies reviewed, versioned `db/migrations/*.sql` files through `op.execute` | Migration tooling only; never imported by API/MCP/domain runtime |
| `pyjwt[crypto]==2.15.1` | exact | Verify OIDC JWT issuer, audience, algorithm, signature and expiry in the API auth middleware | Deterministic verification of verified-config values; no network calls |
| `langgraph-checkpoint-postgres==3.2.1` | exact | Durable LangGraph checkpoint storage in the tenant-isolated `agent_state` schema | Adapter behind `TenantAwareCheckpointer`; never a tenant-facing query surface |

The Alembic environment records applied filenames and SHA-256 digests in a small
framework-owned ledger table (`public.schemadrift_applied_migrations`) so re-runs are
idempotent and a changed, previously applied file fails closed. This is migration
bookkeeping, not application DDL; all domain DDL remains in the reviewed
`db/migrations/*.sql` files.

No other declared dependency is added, removed, upgraded, or loosened. `uv.lock` is
regenerated from these exact pins with `uv add`; no floating range is introduced.
Transitive packages pulled by these three (`sqlalchemy`, `mako`, `markupsafe`,
`psycopg-pool`, and the `cryptography` extra for `pyjwt`) are accepted only as the
necessary, lock-pinned consequences of the three approved direct dependencies.

## Alternatives considered

| Option | Advantages | Disadvantages | Reason |
|---|---|---|---|
| Plain SQL runner (`psql` / custom script) | No new dependency | No version ledger, no deterministic ordering, arbitrary path risk, no auditable applied-state | Rejected — violates deterministic, reviewed-migration requirement |
| Floating ranges (`alembic>=1`) | Easier upgrades | Lock not authoritative; supply-chain and reproducibility drift | Rejected — violates constitution.md §4 |
| Rely on `pyjwt` transitively via MCP/LangGraph | No new direct declaration | Unpinned indirect version, update churn, no explicit security review | Rejected — OIDC verification must be an explicit, reviewed direct dependency |
| Hand-rolled checkpointer saver | Full control | Reimplements LangGraph checkpoint protocol; serialization and resume bugs; high maintenance | Rejected — use the pinned PostgreSQL saver behind a tenant-aware adapter |
| Defer Phase 2 dependencies | No change now | Blocks T013/T019/T020 and all user stories | Rejected — release blocker |

## Consequences

### Positive
- OIDC verification and checkpoint storage use reviewed, lock-pinned libraries instead of ad-hoc code.
- Migration application has a deterministic framework and a fixed, reviewed SQL source directory.
- Dependency review is explicit and reproducible from `uv.lock`.

### Negative / trade-offs
- Three direct packages plus their transitive set enlarge the dependency and security-scan surface.
- Exact pins require a reviewed dependency-update slice for future patch upgrades.

### Security and privacy impact
- Tenant isolation: no change; the checkpointer remains behind a tenant-authorized adapter and `agent_state` RLS.
- Authorization/autonomy tier: no permission, scope, or autonomy tier is changed.
- Data egress/retention: no new network destination or retention change; no runtime egress from these libraries.
- Secrets/credentials: no DSN, token, or key is embedded in `pyproject.toml`, `alembic.ini`, or code; the migration URL is read from `DATABASE_URL` at operator run time and is never logged.
- Threat-model changes: none; threat register entries for dependency/tool poisoning continue to be mitigated by the lock and review.

### Reliability and operability
- Failure modes: missing `DATABASE_URL` fails closed; unverified/incompatible transitive versions are caught by `uv lock --check` and CI.
- Recovery/rollback: revert the three lines and regenerate the lockfile; no data migration is involved.
- Observability/alerts: dependency scan (`pip-audit`) and lock-drift check cover the change.
- Cost/latency/resource impact: no new paid service, model, or budget; local libraries only.

## Verification

```bash
uv sync --all-groups
uv run python -c "import alembic, jwt, langgraph.checkpoint.postgres"
uv lock --check
uv run pytest -q tests/unit/test_dependencies.py
uv run pytest -q
uv run pip-audit
```

`tests/unit/test_dependencies.py` asserts the exact pins are direct dependencies, that
this ADR exists with an Approval record, and that the Alembic config uses the fixed
reviewed SQL directory.

## Rollback / migration plan

Remove the three direct dependency lines from `pyproject.toml`, run `uv lock` to restore
the prior lock, and run `uv sync --all-groups`. This is reversible and involves no
database migration, data change, or configuration migration. Rollback must also revert
the Alembic skeleton introduced alongside it; no applied migration history is rewritten.

## Approval record

- **Human approver:** Mohamedhazeem (project owner)
- **Approval date:** 2026-12-02
- **Scope of approval:** exactly three new pinned direct dependencies — `alembic`, `pyjwt[crypto]`, `langgraph-checkpoint-postgres`; their normal lock-pinned transitive packages; no other dependency or budget change.
- **Evidence/PR:** owner approval recorded in the 2026-12-02 Phase 2 task briefing; PR link to be attached on commit.
