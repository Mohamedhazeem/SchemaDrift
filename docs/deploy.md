# SchemaDrift — Deployment Guide

**Audience:** Operators deploying SchemaDrift.
**Status:** Deployment guide for the `001-schema-migration-guardian` feature.

SchemaDrift is a modular monolith deployed as separate processes/containers from one
repository: the FastAPI API, the MCP tool server, and the sandbox runner. This guide
covers the local development Compose stack and the Kubernetes/Helm deployment. It does
not add any production database credential, write path, or external destination.

> **Path note:** the development Compose file in this repository is
> `infra/compose/docker-compose.yml`. The Helm chart is planned at
> `infra/deploy/helm/schemadrift` and is introduced by the deployment slice; it is not
> yet present in the tree. Do not assume either path exists until the slice lands.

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
uv run uvicorn schemadrift.main:app --reload --app-dir apps/api/src
```

The Compose file requires a local `POSTGRES_PASSWORD` from the ignored local env. These
are development-only fixture credentials and must never be reused for any external
environment. The local stack does not contact any external target database.

## 3. Kubernetes with Helm (planned)

The Helm chart at `infra/deploy/helm/schemadrift` packages the API, MCP server, and
sandbox runner as separate workloads. When the chart is present, the deployment flow is:

```bash
# Render first to inspect the manifests; do not apply blindly.
helm template schemadrift infra/deploy/helm/schemadrift \
  --values infra/deploy/helm/schemadrift/values.production.yaml | less

# Apply to the target cluster/namespace.
helm upgrade --install schemadrift infra/deploy/helm/schemadrift \
  --namespace schemadrift --create-namespace \
  --values infra/deploy/helm/schemadrift/values.production.yaml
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