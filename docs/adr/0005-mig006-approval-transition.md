# ADR-0005 — Narrow MIG006 to allow schemadrift_approval_transition column UPDATE on app.approvals

- **Status:** Accepted
- **Date:** 2026-12-02
- **Decision owners:** Mohamedhazeem (project owner), Security lead
- **Related spec/tasks:** `docs/architecture.md` §5.6; `scripts/ci/check_migrations.py` rule MIG006; `db/migrations/0010_approval_functions.sql`; constitution §3.5/§6.2/§9; ADR-0002; ADR-0004
- **Supersedes:** None (narrows MIG006 scope added by ADR-0002; does not weaken any other control)

## Context

`scripts/ci/check_migrations.py` rule **MIG006** ("write GRANT on audit table is forbidden") is a
fail-closed static gate over `db/migrations/*.sql`. It currently flags **any** `GRANT` carrying a
write privilege on any table whose name contains `audit` or `approval`, regardless of grantee.

`docs/architecture.md` §5.6, however, requires a **narrowly scoped, column-level** write grant for
the NOLOGIN, non-BYPASSRLS transition-function owner `schemadrift_approval_transition`, which backs
the fixed `SECURITY DEFINER` functions `app.decide_approval`, `app.claim_approved_action`, and
`app.finish_approved_action`:

```sql
GRANT UPDATE (
  decision, decided_by, decided_at,
  execution_status, execution_attempts, execution_lease_expires_at,
  execution_started_at, execution_completed_at, last_error_code,
  external_resource_id, external_resource_url, external_result
) ON app.approvals TO schemadrift_approval_transition;
```

Migration `db/migrations/0010_approval_functions.sql` implements those functions but, as shipped,
omits this `GRANT UPDATE` — the transition owner would own the functions yet lack the table-level
`UPDATE` privilege required for `SET ...` inside them on a live database, contradicting §5.6.
Simultaneously, a broad reading of MIG006 rejects exactly that §5.6 statement. The two controls
conflict; one must be clarified without weakening the other.

**Tier-0 note:** `scripts/ci/` is a protected asset (constitution §9; ADR-0002/ADR-0004). This
edit is explicitly human-authorized by the project owner (2026-12-02) and recorded here, and it
**narrows** (not weakens) an enforcement rule while re-adding the §5.6 grant. No `.specify/*` file
and no pre-existing ADR (including `docs/adr/0001-retention-approval-notification.md`) is modified.

## Decision

1. **Narrow MIG006 scope** in `scripts/ci/check_migrations.py`, keeping rule id `MIG006` and
   fail-closed behavior. A `GRANT` statement targeting an audit/approval table that carries a write
   privilege remains forbidden **unless** it matches, exactly, the single allowed form:

   ```sql
   GRANT UPDATE (<non-empty column-list>) ON app.approvals TO schemadrift_approval_transition;
   ```

   The exemption is a **full-statement match** on whitespace-normalized SQL and applies only when:
   - privilege is `UPDATE` restricted to an explicit, non-empty column list (`UPDATE (<cols>)`);
   - target table is exactly `app.approvals` (no other `approval*`/`audit*` table);
   - grantee is exactly `schemadrift_approval_transition` (nothing else);
   - no additional privileges and no `WITH GRANT OPTION` are present.
2. **Unchanged protections.** MIG006 still flags any `UPDATE`/`DELETE`/`TRUNCATE`/`ALL` `GRANT`
   to `schemadrift_app` on any approvals table, still forbids `UPDATE`/`DELETE`/`TRUNCATE`/`ALL` on
   any audit/approval table to any grantee, still forbids **every** write grant to
   `schemadrift_app`/`schemadrift_audit_writer` on `app.audit_events` other than append-only
   `INSERT`, still targets no other role, still emits
   no secret/DSN/value, and still exits non-zero on any finding. `app.audit_events` remains
   append-only; `schemadrift_approval_transition` receives **no** `INSERT`/`DELETE`/`TRUNCATE`/`ALL`
   and **no** table-wide (non-column) `UPDATE`, and nothing on any other table.
   Table-wide `GRANT UPDATE ON app.approvals TO schemadrift_approval_transition` (no column list)
   remains flagged. No grant to `schemadrift_app` on any approvals or `app.audit_events` table is
   added or exempted; `schemadrift_app` remains exactly as before (it is not write-protected here
   against append-only `INSERT`, which MIG006 does not flag, matching current `0008` behavior).
3. **Re-add grant** `GRANT UPDATE (<exactly the 12 columns the three functions modify>) ON
   app.approvals TO schemadrift_approval_transition;` to `db/migrations/0010_approval_functions.sql`.
   The granted column set equals, exactly, the union of columns `SET` by `app.decide_approval`
   (`decision`, `decided_by`, `decided_at`), `app.claim_approved_action` (`execution_status`,
   `execution_attempts`, `execution_lease_expires_at`, `execution_started_at`), and
   `app.finish_approved_action` (`execution_status`, `execution_lease_expires_at`,
   `execution_completed_at`, `last_error_code`, `external_resource_id`, `external_resource_url`,
   `external_result`); 12 distinct columns, no more. It is issued while migration role
   `schemadrift_migrator` (table owner) is active, before `SET ROLE schemadrift_approval_transition`,
   matching §5.6 ordering; `schemadrift_approval_transition` remains NOLOGIN, non-superuser,
   non-owner, non-BYPASSRLS and gets no `WITH GRANT OPTION`.
4. **No runtime capability change.** No production write/DDL tool, arbitrary SQL path, role, or
   permission for `schemadrift_app` is added; `schemadrift_app` receives nothing new.

## Alternatives considered

| Option | Advantages | Disadvantages | Reason |
|---|---|---|---|
| Leave MIG006 unnarrowed; drop the §5.6 grant | No change to Tier-0 checker | `app.decide_approval`/`claim_approved_action`/`finish_approved_action` cannot `UPDATE app.approvals`; contradicts architecture §5.6; functions are non-functional on a live DB | Rejected |
| Grant table-wide `UPDATE` on `app.approvals` to `schemadrift_approval_transition` | Simpler grant | Owner could mutate immutable fields (`action_payload`, `action_hash`, `tier`, `action_type`, `requested_by`, `expires_at`, `idempotency_key`, `tenant_id`, `id`, …); violates §5.6 least privilege | Rejected |
| Exempt any grantee other than `schemadrift_app`, or any `UPDATE` on `app.approvals` | Less strict matching | Weakens MIG006; allows write grants on approvals/audit tables | Rejected |
| Grant `UPDATE` to `schemadrift_app` instead | Reuse app role | `schemadrift_app` must never write approvals; bypasses fixed `SECURITY DEFINER` transitions; violates §5.6/§6.2 | Rejected |
| Allow `WITH GRANT OPTION` on the transition grant | Flexible re-granting | `schemadrift_approval_transition` could propagate write; not in §5.6 | Rejected |
| Carve out only `GRANT UPDATE (…)` without full-statement match | Smaller diff | A superset statement (extra privilege/grantee/`WITH GRANT OPTION`) could slip past; not fail-closed | Rejected |

## Consequences

### Positive
- §5.6 and MIG006 are consistent; the transition owner can perform its fixed transitions with
  least privilege; offline `alembic upgrade head --sql` and `check_migrations.py` both pass.
- MIG006 becomes **more** precise (full-statement match) without admitting anything beyond the
  single §5.6 grant; `app.audit_events` append-only and `schemadrift_app` protections are intact.

### Negative / trade-offs
- One narrow, human-reviewed exception now exists in a Tier-0 checker; correctness depends on exact
  full-statement matching, which is covered by focused unit tests.
- Editing an already-applied `0010_approval_functions.sql` changes its recorded SHA-256 in
  `schemadrift_applied_migrations`; online re-application would require operator reconciliation
  (see Rollback). Offline `--sql` generation is unaffected. No shared environment is targeted here.

### Security and privacy impact
- **Tenant isolation:** unchanged; grant is per-statement, no RLS change; `schemadrift_approval_transition` remains no-BYPASSRLS, NOLOGIN, non-owner.
- **Authorization/autonomy tier:** unchanged; no tool/autonomy/approval-scope change; `schemadrift_app` unchanged; production writes remain prohibited; transitions still flow only through fixed `SECURITY DEFINER` functions with tenant/actor/step-up checks.
- **Data egress/retention:** none.
- **Secrets/credentials:** no secret, DSN, token, or raw literal added; checker output prints only rule id + `path:line`.
- **Threat-model changes:** none added; attack surface reduced by restoring least-privilege column scoping; `audit_events` append-only retained.

### Reliability and operability
- **Failure modes:** any non-exempt write grant on audit/approval tables exits non-zero (MIG006); malformed statements are not exempted.
- **Recovery/rollback:** see Rollback.
- **Observability/alerts:** CI blocks on any finding; deterministic message.
- **Cost/latency/resource impact:** negligible static scan time; no runtime effect.

## Verification

```bash
uv run python scripts/ci/check_migrations.py                      # → 0
uv run python scripts/ci/check_no_production_write_tools.py       # → 0
uv run python scripts/ci/check_docs.py                            # → 0
uv run pytest -q                                                  # → 0
uv run pytest -q tests/unit/test_ci_checks.py tests/unit/test_migrations.py   # MIG006 focused
uv run ruff check apps/api apps/mcp packages/python scripts/ci tests/unit      # → 0
uv run ruff format --check apps/api apps/mcp packages/python scripts/ci tests/unit  # → 0
uv run mypy apps/api/src apps/mcp/src packages/python/src         # → 0
env DATABASE_URL='postgresql+psycopg://localhost/schemadrift' uv run alembic -c alembic.ini upgrade head --sql  # → 0
```

Focused unit coverage (no skip/xfail):
- `GRANT UPDATE (<cols>) ON app.approvals TO schemadrift_approval_transition;` accepted.
- `GRANT UPDATE … ON app.approvals TO schemadrift_app;` rejected with MIG006.
- `GRANT UPDATE …` to `schemadrift_app` on `app.approvals` rejected; table-wide `UPDATE` on
  `app.approvals` for `schemadrift_approval_transition` (no column list) remains flagged;
  `WITH GRANT OPTION` not exempted; `app.audit_events` append-only invariant
  (`test_app_role_has_no_write_privilege_on_audit_or_approval_tables`) holds.
- Real `0010_approval_functions.sql` granted column set equals exactly the 12 columns `SET` by the
  three transition functions; nothing else granted to `schemadrift_approval_transition`.

**Known verification limit (honesty):** Docker is unavailable in this environment; no live PostgreSQL
is started. Verification here is **static** (`check_migrations.py`, unit tests, offline Alembic
`--sql` emission). A live `alembic upgrade head` + `has_table_privilege`/`has_column_privilege`
check against PostgreSQL 18.7 is recommended before merge, not claimed here.

## Rollback / migration plan

- **Code/test rollback:** revert the narrowing in `scripts/ci/check_migrations.py` (restore prior
  MIG006 predicate) and remove the added tests; revert this ADR to rejected/superseded. No data
  migration.
- **Grant rollback:** `REVOKE UPDATE (<12 columns>) ON app.approvals FROM schemadrift_approval_transition;`
  (column-list revoke) or drop/recreate `0010` grant on a fresh database; revert
  `0010_approval_functions.sql`. Reversible; no data change. The transition functions would lose
  `UPDATE` ability on live DBs until re-granted.
- **Applied-ledger note:** if `0010` was already applied online with a recorded digest, the operator
  must reconcile `schemadrift_applied_migrations.sha256` for `0010_approval_functions.sql`
  (operator-mediated; not an agent action) or apply the `GRANT` as a new additive migration. In this
  slice `0010` is edited before any shared apply; nothing is committed.
- **Restoring strictness:** revert exemption to re-forbid all MIG006 matches.

## Approval record

- **Human approver:** Mohamedhazeem (project owner)
- **Approval date:** 2026-12-02
- **Scope of approval:** explicit human authorization to (a) make a focused edit to protected
  Tier-0 `scripts/ci/check_migrations.py` rule **MIG006** narrowing it for the single allowed form
  `GRANT UPDATE (<col-list>) ON app.approvals TO schemadrift_approval_transition` while keeping it
  fail-closed, keeping all other write-grant prohibitions incl. `schemadrift_app`, keeping
  `app.audit_events` append-only, and not weakening any other gate or test; and (b) re-add the
  §5.6 column-scoped `GRANT UPDATE (<exactly the columns the functions update>) ON app.approvals TO
  schemadrift_approval_transition` in `db/migrations/0010_approval_functions.sql`. No `.specify/*`
  file and no `docs/adr/0001-retention-approval-notification.md` is modified; no other Tier-0 asset,
  dependency, permission, network destination, production write, or migration history outside
  `0010_approval_functions.sql` is changed. **No commit.**
- **Evidence/PR:** this ADR; verification commands above; focused tests in
  `tests/unit/test_ci_checks.py`, `tests/unit/test_migrations.py`. PR link to be attached on commit.
