# MCP Tool Catalog — 001-schema-migration-guardian

All tools are read-only with respect to the **target** database (no target writes or
DDL), tenant/analysis-scoped, authenticated with an audience-bound service token, and
dispatched to fixed application services. The server never accepts arbitrary SQL.
`explain_candidate_plan` executes the candidate DDL only inside the disposable sandbox,
never against the target. Each tool has a pinned name/version/description hash, tier,
scope, timeout, output cap, and retryability class in the reviewed manifest.

| Tool | Tier | Purpose | Key inputs | Retryable |
|---|---|---|---|---|
| `inspect_schema_catalog` | 1 | Fixed catalog metadata (tables/columns/indexes/constraints) | `profile_id`, `allowed_schemas`, object IDs | yes (transient) |
| `inspect_query_statistics` | 1 | Bounded `pg_stat_statements` read with coverage metadata | `profile_id`, limits | yes (transient) |
| `inspect_activity_snapshot` | 1 | Point-in-time `pg_stat_activity`/`pg_locks` | `profile_id` | no |
| `search_repository_symbols` | 1 | Exact/lexical symbol references in a pinned snapshot | `repository_snapshot_id`, symbols | yes |
| `search_runbooks` | 1 | FTS/BM25 runbook retrieval | `project_id`, query, top-k | yes |
| `explain_candidate_plan` | 2 | Plain `EXPLAIN (FORMAT JSON)` in the sandbox | `sandbox_run_id`, query IDs | no |

## Input rules

- Values are bound parameters; dynamic identifiers MUST pass an exact allowlist and be
  quoted with `psycopg.sql.Identifier`.
- The model supplies only tool name and structured arguments from the authorized set; it
  cannot supply SQL text, filesystem paths, URLs, tenant IDs, or scopes.
- `explain_candidate_plan` fails closed if any `ANALYZE`/execute option is present.

## Output rules

- Responses use the common envelope, are capped in bytes/rows, and are validated for
  tenant/analysis/source identity before entering graph state.
- Missing telemetry is reported as `unavailable`/`partial` with explicit coverage; never
  as evidence of absence.

## Authorization

- The MCP server rechecks tenant, actor, analysis ownership, capability scope, tool
  version/hash, and tier on every call; upstream agent claims are not trusted without a
  lookup. Unknown tools/hashes/scopes fail closed.