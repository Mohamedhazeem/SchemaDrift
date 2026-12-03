# ADR-0004 — Additive Tier-0 assets for isolation and contract enforcement

- **Status:** Accepted
- **Date:** 2026-12-02
- **Decision owners:** Mohamedhazeem (project owner), Security lead
- **Related spec/tasks:** tasks.md T024 (`scripts/ci/gen_contracts.py`), T025/T053 (`tests/security/test_isolation.py`); constitution.md §8–§9; security.md §3.2; AGENTS.md "Stop and escalate" list
- **Supersedes:** None

## Context

Constitution.md §9 classifies `tests/security/` and `scripts/ci/` as Tier-0 protected
assets: an agent must stop and request human review before modifying them. The Phase 2
plan requires two new files in those directories:

- `tests/security/test_isolation.py` — the cross-tenant isolation test harness required
  by tasks T025 and T053 and by security.md §3.2.
- `scripts/ci/gen_contracts.py` — the deterministic generated-contracts pipeline
  required by task T024.

Both files are **new**. No existing Tier-0 file, check, threshold, fixture, or migration
history is edited or removed by this decision. The owner granted explicit approval on
2026-12-02 to create these assets, with the condition that they are additive and do not
weaken any existing control. This ADR records that approval before implementation; the
files themselves are created in their owning tasks (T024 and T025/T053), not in the
dependency/skeleton slice.

## Decision

1. Create `tests/security/test_isolation.py` as a **new, additive** security test module.
   It must prove that Tenant A cannot read, update, resume, or retrieve Tenant B's
   resources across API, repository, MCP, cache, and checkpoint paths, and that denials
   are non-enumerating. It must add assertions only; it must not delete, skip, xfail, or
   relax any existing isolation check or threshold.
2. Create `scripts/ci/gen_contracts.py` as a **new, additive**, deterministic,
   stdlib-only CI generator for JSON Schema/OpenAPI contracts. It must fail closed,
   print only rule ids and `path:line` (no secrets), and use no database, network, LLM,
   or shell-from-content execution. It must not remove or weaken the existing CI
   enforcement scripts (`check_migrations.py`, `check_no_production_write_tools.py`,
   `check_docs.py`) documented in ADR-0002.
3. Neither file adds a runtime capability: both are development-time tests/tools outside
   the API, MCP, and domain runtime dependency direction.
4. Any later change that modifies an existing Tier-0 file, threshold, or generated
   contract requires its own ADR and human approval; this ADR authorizes creation only.

## Alternatives considered

| Option | Advantages | Disadvantages | Reason |
|---|---|---|---|
| Skip the ADR and create the files directly | Faster | Violates constitution.md §9 Tier-0 approval rule | Rejected — mandatory human approval and ADR |
| Modify an existing security test instead of adding a new file | No new path | Weakens/replaces an approved Tier-0 asset | Rejected — explicitly disallowed by the approval scope |
| Put isolation checks in `tests/unit/` | No Tier-0 write | Wrong assurance class; misses the security gate | Rejected — isolation gates belong in `tests/security/` |
| Hand-maintain contracts without a generator | No new script | Duplicate shapes drift from source schema | Rejected — constitution.md §5 requires generated contracts |

## Consequences

### Positive
- The two Tier-0 files are created under explicit, recorded human authority.
- Existing security gates and CI enforcement remain intact and untouched.
- Isolation and contract drift become deterministic, testable CI signals.

### Negative / trade-offs
- New Tier-0 files must be reviewed by a human before merge; they cannot be auto-merged.
- Test runtime and CI time increase slightly.

### Security and privacy impact
- Tenant isolation: strengthened by additive cross-tenant tests; no existing isolation assertion is removed.
- Authorization/autonomy tier: unchanged; no tool or approval scope is added.
- Data egress/retention: none; no external destination is contacted.
- Secrets/credentials: no secret value, DSN, or token is printed or persisted by either asset.
- Threat-model changes: none; cross-tenant disclosure remains a release blocker.

### Reliability and operability
- Failure modes: `test_isolation.py` fails on any cross-tenant disclosure; `gen_contracts.py` exits non-zero on contract drift or malformed source schema.
- Recovery/rollback: remove only the newly added file; no existing gate is affected.
- Observability/alerts: failures block CI merge through the existing pipeline.
- Cost/latency/resource impact: bounded local test/CI time only.

## Verification

The owning tasks must run these commands when each file is created:

```bash
uv run pytest -q tests/security/test_isolation.py
uv run pytest -q tests/integration tests/security
uv run python scripts/ci/gen_contracts.py --check
uv run ruff check scripts/ci tests/security tests/unit
uv run ruff format --check scripts/ci tests/security tests/unit
uv run python scripts/ci/check_no_production_write_tools.py
```

The current slice only records the approval; its own gate is:

```bash
uv run pytest -q tests/unit/test_dependencies.py
uv run python scripts/ci/check_docs.py
```

## Rollback / migration plan

Rollback consists of deleting only the two newly created files in their owning tasks.
This is reversible and involves no database migration, data change, or configuration
migration. No pre-existing Tier-0 asset is modified, so rollback cannot remove an
existing protection.

## Approval record

- **Human approver:** Mohamedhazeem (project owner)
- **Approval date:** 2026-12-02
- **Scope of approval:** create new files `tests/security/test_isolation.py` and `scripts/ci/gen_contracts.py` as additive Tier-0 assets only; do not weaken or delete any existing check, threshold, fixture, or migration history.
- **Evidence/PR:** owner approval recorded in the 2026-12-02 Phase 2 task briefing; PR link to be attached on commit.
