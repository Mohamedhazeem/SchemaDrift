# REST/SSE API — 001-schema-migration-guardian

Base: `apps/api`. All routes require a verified OIDC session; tenant is derived from the
membership resolver, never from the client. Errors use a typed, non-enumerating shape
(wrong-tenant → 404/403 without disclosing existence).

## Health

| Method | Path | Purpose |
|---|---|---|
| GET | `/health/live` | Liveness (no external probes) |
| GET | `/health/ready` | Readiness (application DB only) |

## Analyses

| Method | Path | Purpose |
|---|---|---|
| POST | `/analyses` | Create an analysis (multipart: migration file + profile + snapshot) → `AnalysisRun` |
| GET | `/analyses/{id}` | Get report/status (complete/partial/failed/awaiting_approval/cancelled) |
| GET | `/analyses/{id}/events` | SSE progress stream (tenant-scoped channel) |
| POST | `/analyses/{id}/cancel` | Request cancellation (idempotent) |
| POST | `/analyses/{id}/sandbox` | Request sandbox validation (creates a Tier-2 approval) |

## Approvals

| Method | Path | Purpose |
|---|---|---|
| GET | `/approvals/{id}` | View pending/approved action (payload + action hash + expiry) |
| POST | `/approvals/{id}/decision` | Approve/reject (calls `decide_approval`; Tier-3 needs step-up) |

## Reference data

| Method | Path | Purpose |
|---|---|---|
| GET | `/projects` | List tenant projects |
| POST | `/projects` | Create project |
| GET | `/database-profiles` | List connection profiles (metadata only, no secrets) |
| POST | `/database-profiles` | Register a read-only profile (`secret_ref`) |
| POST | `/repository-snapshots` | Pin a repository snapshot (GitHub App or safe ZIP) |

## Rules

- No route accepts raw SQL, shell, URLs, or file paths from the client for execution.
- No production write/DDL route exists; none may be added.
- State-changing routes are CSRF/origin-checked; cookies are Secure/HttpOnly/SameSite.
- The API sets `app.tenant_id`/`app.actor_id`/`app.step_up_verified` transaction-locally
  before repository operations; the pool never reuses tenant context across transactions.