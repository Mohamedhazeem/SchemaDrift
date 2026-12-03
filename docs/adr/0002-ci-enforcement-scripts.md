# ADR-0002 — Deterministic CI enforcement scripts

- **Status:** Accepted
- **Date:** 2026-12-02
- **Decision owners:** Project owner, Backend lead
- **Related spec/tasks:** tasks.md T010; AGENTS.md verification gates; constitution.md §8–§9
- **Supersedes:** None

## Context

`.github/workflows/ci.yml` and `AGENTS.md` reference three scripts under the protected
`scripts/ci/` directory (`check_migrations.py`, `check_no_production_write_tools.py`,
`check_docs.py`) that did not exist, so those CI steps could not pass. The constitution
(§9) classifies `scripts/ci/` as a Tier-0 protected asset; creating new files there
requires explicit human approval and a recorded ADR.

## Decision

1. Add three **new** deterministic, stdlib-only CI enforcement scripts in `scripts/ci/`:
   - `check_migrations.py`: static policy checks over `db/migrations/*.sql`.
   - `check_no_production_write_tools.py`: source scan for forbidden production-write
     capabilities (production-write/DDL tool names, `EXPLAIN ANALYZE`, arbitrary SQL
     execution from request/model input, shell execution). Plain `EXPLAIN (FORMAT JSON)`
     in the sandbox remains allowed.
   - `check_docs.py`: minimal documentation-consistency checks (README references the
     three scripts and the feature branch; `docs/security.md` §9 retention matches the
     90-day decision in ADR-0001; `constitution.md` and `AGENTS.md` still prohibit
     production writes).
2. Add unit tests `tests/unit/test_ci_checks.py` that exercise each checker directly on
   synthetic trees (benign tree accepted; forbidden artifact rejected with the right
   rule id). No subprocess or shell is used.
3. Add a short "CI enforcement checks" section to `README.md` so the docs check has a
   stable source of truth for the script names and the feature-branch name.
4. These checks are **additive**. No existing CI step, quality gate, tool schema,
   permission, autonomy tier, or constitution rule is removed, skipped, or weakened.
   The existing CI docs step is retained; `check_docs.py` is added behind it.
5. Each checker fails closed (non-zero exit) with clear messages containing only a rule
   id and `path:line`. No secret value, raw environment variable, DSN, or token is
   printed. Checkers use no database, network, LLM, or shell-from-content execution.

## Alternatives considered

| Option | Advantages | Disadvantages | Reason |
|---|---|---|---|
| Inline the checks in `ci.yml` | No new files | CI YAML becomes untestable policy logic | Rejected — checks must be deterministic and unit-tested |
| LLM-based migration review | Flexible | Non-deterministic; may send content to a model; cost | Rejected — violates constitution §6–§7 |
| Defer the checks | No work now | CI references missing scripts; gates cannot pass | Rejected — release blocker |

## Consequences

### Positive
- CI-referenced scripts now exist and are deterministic and unit-tested.
- Production-write and retention-policy drift is caught before merge.

### Negative / trade-offs
- Heuristic source scanning can produce false positives; a new legitimate primitive
  requires a reviewed rule update via ADR, never an ad-hoc suppression.

### Security and privacy impact
- Adds no runtime capability: these are development-time, read-only static checks.
- No production write path, credential, network destination, or permission is added.
- No LLM or external service receives source or migration content.

### Reliability and operability
- Failure mode: a checker exits non-zero and CI blocks the merge.
- Recovery: fix the offending artifact or extend the allowlist via reviewed ADR.

## Verification

```bash
uv run python scripts/ci/check_migrations.py
uv run python scripts/ci/check_no_production_write_tools.py
uv run python scripts/ci/check_docs.py
uv run pytest -q tests/unit/test_ci_checks.py
uv run ruff check scripts/ci tests/unit/test_ci_checks.py
uv run ruff format --check scripts/ci tests/unit/test_ci_checks.py
uv run mypy apps/api/src apps/mcp/src packages/python/src
uv run pytest -q
```

## Rollback / migration plan

Revert the five new files and the small `README.md` documentation addition. No database
migration, data change, or configuration change is involved. Rolling back removes the
new checks only; it does not remove any pre-existing gate.

## Approval record

- **Human approver:** Mohamedhazeem (project owner)
- **Approval date:** 2026-12-02
- **Scope of approval:** (a) create new files in the protected `scripts/ci/` directory;
  (b) create a minimal `check_docs.py` while keeping the existing CI docs step.
- **Evidence/PR:** recorded in this ADR; PR link to be attached on commit.
