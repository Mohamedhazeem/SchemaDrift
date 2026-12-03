# SchemaDrift — Deployment Guide

**Audience:** Operators deploying SchemaDrift.
**Status:** Deployment guide for the `001-schema-migration-guardian` feature.

SchemaDrift is a modular monolith deployed as separate processes/containers from one
repository: the FastAPI API, the MCP tool server, and the sandbox runner. This guide
covers the local development Compose stack and the Kubernetes/Helm deployment. It does
not add any production database credential, write path, or external destination.

> **Path note:** two Compose files exist in this repository. The base local database
> is defined in `infra/compose/docker-compose.yml` (used by `quickstart.md`). A fuller
> digest-pinned development stack (Postgres, API, MCP, sandbox with `network_mode: "none"`)
> lives in `deploy/compose.dev.yaml`. The Helm chart is checked in at
> `deploy/helm/schemadrift`.

## 1. Image and version pinning

- Pin every container image by **digest** (`image@sha256:...`), never by a floating
  `latest` tag. This applies to the API, MCP server, sandbox runner, and the PostgreSQL
  sandbox image.
- Application dependency versions are pinned in `uv.lock` and `apps/web/package-lock.json`.
  The runtime baseline is Python 3.13.17, Node.js 24 LTS, Next.js 16.4.6, FastAPI 0.163.1,
  LangGraph 1.2.24, Pydantic 2.14.4, Psycopg 3.3.9, MCP Python SDK 2.3.0, and PostgreSQL 18.7.
- A newer patch is adopted only through a dependency-update change with CI, vulnerability
  review, and updated compatibility notes. Do not replace a pin with `latest`.

## 2. Local development with Compose

The dev Compose stack runs only a local PostgreSQL 18.7 container with a named volume,
a health check, and the app-role bootstrap from `db/roles/`.

```bash
# From the repository root
cp .env.example .env   # fill local-only values; .env is git-ignored
docker compose -f infra/compose/docker-compose.yml up -d postgres
uv sync --all-groups
PYTHONPATH=packages/python/src:apps/api/src uv run uvicorn schemadrift.main:app --reload
```

The Compose file requires a local `POSTGRES_PASSWORD` from the ignored local env. These
are development-only fixture credentials and must never be reused for any external
environment. The local stack does not contact any external target database.

For a fuller local stack mirroring deployment topology (PostgreSQL with pg_isready
healthcheck, API, MCP server, and a network-isolated sandbox runner), use
`deploy/compose.dev.yaml`:

```bash
docker compose -f deploy/compose.dev.yaml up -d
```

All images in `deploy/compose.dev.yaml` are digest-pinned (the committed digests are
`sha256:000...` placeholders that CI replaces with real digests), containers are
read-only with all capabilities dropped, and the sandbox service uses
`network_mode: "none"` so it has no egress. Note that `app` and `mcp` set
`PGOPTIONS=-c default_transaction_read_only=on`, which forces read-only transactions
for those services' own connections too; the API persists analysis runs and audit rows,
so drop that setting from the app/MCP environment if local runs fail with read-only
transaction errors. It is defense-in-depth intended for target-database connections,
not for the application's own pool.

## 3. Kubernetes with Helm

The Helm chart at `deploy/helm/schemadrift` is checked in. It renders the API
workload: digest-pinned image, non-root UID/GID 10001, read-only root filesystem,
all capabilities dropped, `seccompProfile: RuntimeDefault`, no service-account token
mounted, capped resources, optional HPA, and a Secret resolved via `existingSecret`
(or an empty `create: true` skeleton to be filled by your sealed/external secret
manager). The chart has no baked-in secret values and no floating tags. Replace the
placeholder digest in `values.yaml` with the digest your CI publishes before deploying.

Note: the chart currently deploys the API only. It does not deploy the MCP server,
the sandbox runner, or any `NetworkPolicy`, so sandbox egress is not enforced at the
Kubernetes layer; in the dev stack it is enforced by `network_mode: "none"` in
`deploy/compose.dev.yaml`. Deploy network-policy/sandbox isolation separately before
any production use.

```bash
# Render first to inspect the manifests; do not apply blindly.
helm template schemadrift deploy/helm/schemadrift \
  --values deploy/helm/schemadrift/values.yaml | less

# Apply to the target cluster/namespace.
helm upgrade --install schemadrift deploy/helm/schemadrift \
  --namespace schemadrift --create-namespace \
  --values deploy/helm/schemadrift/values.yaml
```

Deployment rules:

- **No production database credentials in values or manifests.** The target database is
  reached only through a read-only role whose credentials live in a secret manager and
  are referenced by `secret_ref`, never inlined. The application database DSN is injected
  from a secret, not committed.
- **Digest-pinned images** for all workloads, including the sandbox PostgreSQL image.
- **Network egress** is restricted to registered database endpoints and the configured
  model provider; the sandbox has no production or cloud-metadata route.
- **Separate service identities** for the API, MCP server, and sandbox runner; the sandbox
  runner receives a one-run capability token and no application DB password, GitHub token,
  or model API key.
- **Read-only target role** (`schemadrift_target_ro`) is provisioned on each target cluster
  by its DBA, not created by SchemaDrift.

## 4. Configuration

Configuration is supplied through environment variables (see `.env.example` for the full
name list with safe placeholders). A blank provider/profile configuration disables the
corresponding adapter cleanly. Secrets are provided by the deployment's secret manager and
must never be committed to source control.

Key safety-relevant settings (defaults, configurable downward only):

| Setting | Default |
|---|---|
| `SCHEMADRIFT_MAX_ANALYSIS_COST_USD` | 0.25 |
| `SCHEMADRIFT_MAX_TOOL_CALLS` | 8 |
| `SCHEMADRIFT_MAX_REFLECTIONS` | 2 |
| `SCHEMADRIFT_MAX_LLM_CALLS` | 3 |

## 5. Post-deploy verification

```bash
curl -fsS http://localhost:8000/health/live
curl -fsS http://localhost:8000/health/ready
uv run python scripts/ci/check_no_production_write_tools.py
uv run python scripts/ci/check_migrations.py
```

Readiness reports only local application database availability; it does not probe external
target databases from liveness. A deployment is not complete until the security suite
proves zero production-write reachability and zero cross-tenant disclosure.

## 6. Prohibited in every environment

- No production DDL, production data writes, role/permission changes, or production
  migration execution. There is no tool, credential, or UI control for these.
- No arbitrary SQL endpoint and no `EXPLAIN ANALYZE`; production inspection is plain
  `EXPLAIN (FORMAT JSON)` only.
- No secrets, DSNs, tokens, or unredacted sensitive SQL in manifests, logs, or traces.
## 6. Authentication modes

The API refuses every authenticated route unless the auth mode is configured; a
misconfigured deployment returns `503 auth_not_configured`, never open access.

| `SCHEMADRIFT_AUTH_MODE` | Behavior |
|---|---|
| `oidc` (default) | RS256/ES256 via JWKS (`OIDC_ISSUER`/`OIDC_AUDIENCE`/`OIDC_JWKS_URI`). Production mode. |
| `dev` | RS256 tokens minted by the web BFF dev issuer (local development only; keys from `scripts/dev_auth_keys.py`). |
| `disabled` | No middleware; tests only. Never serve traffic with this. |

Operators bring their own OIDC tenant (Auth0, Entra ID, Keycloak, …). The API validates
issuer, audience, signature, expiry, and a per-request single-use `jti` (replayed
tokens are rejected). Tenant membership is re-resolved on every request against
`app.resolve_active_membership`; the tenant header from the client is never trusted
without it. Session cookies (`sd_session`) are `httpOnly`, `SameSite=Lax`, `Secure`
outside development.

The replay cache is per-process. For multi-replica API deployments, front the API with
an IdP that enforces single-use tokens or introduce a shared replay store before scaling
horizontally (tracked in `docs/adr/0008-bff-auth-and-replay-defense.md`).
