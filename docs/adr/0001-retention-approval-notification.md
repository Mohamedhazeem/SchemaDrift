# ADR-0001 — Retention, approval expiry, and notification egress reconciliation

- **Status:** Accepted
- **Date:** 2026-12-02
- **Decision owners:** Backend lead, DBA, Security
- **Related spec/tasks:** spec.md FR-035, FR-045, FR-046; tasks.md T086, T095, T085
- **Supersedes:** None

## Context

`/speckit.analyze` found conflicts between the feature spec and `docs/security.md`:
retention (spec 90-day default vs security.md per-class 30d/180d/1y), approval expiry
(spec 24h vs security.md 7 days), and approver notification (spec in-app+email+webhook
vs no documented egress controls). The constitution requires an ADR for any
data-retention or data-egress change. This ADR records the single source of truth.

## Decision

1. **Retention:** completed analyses, evidence, and audit events are retained **90 days**
   by default, then purged by a controlled, audited purge job (`scripts/ci/purge_retention.py`).
   A shorter period is applied only via operator-mediated configuration; never
   self-service and never longer than 90 days. The public API exposes no hard-delete and
   no retention editor.
2. **Approval expiry:** pending Tier-2/Tier-3 approvals expire after **24 hours**.
3. **Notification:** approvers are notified in-app, by email, and by webhook. Email and
   webhook are treated as outbound third-party egress and require an egress allowlist,
   scoped credentials from the secret manager, and redaction; if this egress is not
   approved, notification falls back to in-app only.
4. `docs/security.md` §9 is updated to match this decision.

## Alternatives considered

| Option | Advantages | Disadvantages | Reason accepted/rejected |
|---|---|---|---|
| Keep security.md per-class (30d/180d/1y) | Longer audit history | Conflicts with spec; more storage/PII exposure | Rejected — spec + clarification govern |
| 90-day default, operator-shortened (chosen) | Single matrix; data minimization | Requires purge job + operator process | Accepted |
| In-app notification only | No egress/secrets | Stalls asynchronous approvers | Rejected as default; fallback if ADR egress denied |
| 7-day approval expiry | More review time | Larger stale-approval window | Rejected — 24h bounds risk |

## Consequences

### Positive
- One retention/approval/notification matrix across spec, security.md, data-model, tasks.

### Negative / trade-offs
- Requires a purge job and an operator runbook; email/webhook add egress and secret scope.

### Security and privacy impact
- Tenant isolation: unchanged (purge is tenant-scoped, audited).
- Authorization/autonomy tier: unchanged (Tier-2/3 still approval-gated).
- Data egress/retention: reduced retention; notification egress allowlisted.
- Secrets/credentials: notification credentials via secret manager, never in tables.
- Threat-model changes: adds a notification-egress row to the threat register.

### Reliability and operability
- Failure modes: purge failure raises an alert; notification failure degrades to in-app.
- Recovery/rollback: retention is forward-fixed; rollback = revert this ADR + docs.
- Observability/alerts: purge and notification failures are audited/alerted.
- Cost/latency/resource impact: negligible; storage reduced.

## Verification

```bash
uv run pytest -q tests/integration/test_retention.py tests/unit/test_notifications.py
uv run python scripts/ci/check_no_production_write_tools.py
```

## Rollback / migration plan

Revert this ADR and the `docs/security.md` §9 change; no data migration required
(retention is a forward policy). Reversible by documentation revert.

## Approval record

- **Human approver:** Mohamedhazeem (project owner)
- **Approval date:** 2026-12-02
- **Evidence/PR:** Approved via the /speckit workflow (this ADR); PR link to be attached on commit.