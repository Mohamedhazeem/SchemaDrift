# ADR-0006 — GitHub App read path and real draft-PR write (egress, dependency, permission)

- **Status:** Accepted
- **Date:** 2026-12-03
- **Decision owners:** Mohamedhazeem (project owner)
- **Related spec/tasks:** spec.md FR-005, FR-037, FR-038, FR-039; tasks.md T060 (US3), T075 (US6); constitution.md §6.2, §6.3 (Tier-3), §9; security.md §3 (egress), §7 (GitHub boundary); AGENTS.md "Stop and escalate"
- **Supersedes:** None

## Context

Two tasks were blocked on a Tier-0 escalation because they add a new network
destination, a new permission scope, and a secret/egress path:

- **T060 (US3)** — a GitHub App *read-only* snapshot source to complement the
  already-complete safe-ZIP importer (`apps/mcp/src/schemadrift_mcp/tools/repository_source.py`).
- **T075 (US6)** — the real `GitHubHttpDraftPublisher`, currently a deliberate
  fail-closed stub (`apps/api/src/schemadrift/infrastructure/github.py`).

Constitution.md §6.2 restricts network egress to registered database endpoints;
§9 requires human review + a recorded ADR before adding a dependency, enabling
new data egress, changing an authorization scope, or altering a security control.
No existing allowlisted path covers GitHub.

The project owner granted explicit approval on 2026-12-03 to implement both the
GitHub App read path and the real draft-PR write, with the constraints below.
This ADR records that approval **before** implementation.

## Decision

1. **New network destination.** `api.github.com` is registered as an approved
   outbound destination for two purposes only: (a) GitHub App installation-token
   minting and read-only repository content fetch (T060); (b) draft pull-request
   creation (T075). No other GitHub endpoint, and no other external host, is
   enabled by this ADR.
2. **No new dependency.** GitHub App JWT signing uses the already-pinned
   `pyjwt[crypto]==2.15.1` (`pyproject.toml:14`). HTTP uses the already-present
   `httpx` (transitive via the pinned FastAPI/Starlette stack). No new package is
   added to the lockfile by this ADR.
3. **New permission scope.** A GitHub App installation token with
   `contents:read` (read path) and `pull_requests:write` (draft-PR path) only.
   No merge, admin, or delete scope is requested or implemented; the publisher
   port remains draft-only by interface segregation.
4. **Secret handling.** The App private key is referenced only by
   `GITHUB_APP_PRIVATE_KEY_SECRET_REF` (a secret-manager reference), never read
   from a raw environment variable, log, trace, or prompt. Installation tokens are
   short-lived, held in memory, and never persisted. Bodies are reduced to a
   SHA-256 digest before any recording, matching the existing fake.
5. **Fail-closed default.** Both adapters MUST fail closed when unconfigured:
   with no secret ref / app id / installation id present, the read source and the
   HTTP publisher raise a typed escalation error and perform no I/O. Real I/O is
   selected only by explicit production configuration at the composition root.
6. **Tier-3 gate unchanged.** Draft-PR creation still requires `interrupt()` +
   authenticated approval bound to the exact action hash + re-authorization +
   idempotency key + uncertain-outcome reconciliation (FR-038). This ADR adds no
   new autonomy and removes no gate.
7. **Egress allowlist.** `api.github.com` is added to the documented egress
   allowlist (`.env.example`, `docs/SETUP.md`, helm values) as an approved
   destination; all other egress remains denied.

## Alternatives considered

| Option | Advantages | Disadvantages | Reason |
|---|---|---|---|
| Keep both adapters fail-closed forever | No egress | US3/US6 not deliverable; MVP incomplete | Rejected — owner approved egress |
| Add a GitHub SDK dependency | Typed client | New dependency + lockfile drift + Tier-0 | Rejected — `pyjwt` + `httpx` already present |
| Request `repo` (full) scope | Simpler | Far broader than needed; violates least privilege | Rejected — `contents:read` + `pull_requests:write` only |
| Log installation token for debugging | Easier triage | Secret leakage, constitution §6.1 violation | Rejected — never logged |

## Consequences

### Positive
- US3 gains a real read path; US6 gains a real draft-PR write, both behind the
  existing Tier-3 gate and fail-closed defaults.
- No new dependency; least-privilege scopes; no secret persistence.

### Negative / trade-offs
- New egress to `api.github.com` must be allowlisted and monitored.
- A GitHub App (app id, installation id, private-key secret) must be provisioned
  out-of-band before the real adapters can run.

### Security and privacy impact
- Tenant isolation: unchanged; tokens are per-installation and short-lived.
- Authorization/autonomy tier: unchanged; Tier-3 gate and fail-closed defaults hold.
- Data egress: adds exactly one approved host (`api.github.com`), read + draft-write only.
- Secrets/credentials: private key by secret-manager ref; tokens in memory only.
- Threat-model changes: adds a GitHub-egress row; token theft mitigated by short TTL
  and no persistence.

### Reliability and operability
- Failure modes: unconfigured adapters fail closed; ambiguous write outcomes map to
  `UNCERTAIN` and reconcile before retry (FR-038).
- Recovery/rollback: unset the GitHub config to revert to fail-closed; no data migration.
- Observability/alerts: egress and approval failures are audited/alerted.
- Cost/latency: bounded by per-call deadlines; no unbounded spend.

## Verification

```bash
uv run pytest -q tests/contract/test_github_publisher.py tests/integration/test_pr_flow.py
uv run pytest -q tests/integration/test_repository_import.py tests/contract/test_github_source.py
uv run python scripts/ci/check_no_production_write_tools.py
uv run ruff check apps/api apps/mcp packages/python
uv run mypy apps/api/src apps/mcp/src packages/python/src
```

## Rollback / migration plan

Remove the GitHub configuration (secret ref, app id, installation id) to return
both adapters to fail-closed behavior. No schema or data migration is required.
Reversible by configuration revert plus revert of this ADR.

## Approval record

- **Human approver:** Mohamedhazeem (project owner)
- **Approval date:** 2026-12-03
- **Scope of approval:** implement the GitHub App read-only snapshot source (T060)
  and the real GitHub draft-PR publisher (T075), adding `api.github.com` as the
  only new egress destination, using existing `pyjwt`/`httpx` (no new dependency),
  with least-privilege scopes, secret-manager-referenced private key, and unchanged
  Tier-3 approval gate.
- **Evidence/PR:** owner approval recorded in the 2026-12-03 converge session; PR link to be attached on commit.