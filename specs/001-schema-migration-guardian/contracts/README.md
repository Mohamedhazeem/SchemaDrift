# Interface Contracts — 001-schema-migration-guardian

This directory defines the external interfaces. Two surfaces exist:

- **REST/SSE API** (`apps/api`) — browser-facing; see [api-endpoints.md](./api-endpoints.md).
- **MCP tool catalog** (`apps/mcp`) — service-facing, pinned and hashed; see
  [mcp-tools.md](./mcp-tools.md).

## Shared rules

- All request/response bodies are strict schemas (`extra='forbid'`); unknown fields rejected.
- `tenant_id` and `actor_id` are derived server-side from the verified OIDC context and
  are never accepted from the client or the model.
- Tool names, descriptions, versions, tiers, and schema hashes are pinned in a reviewed
  manifest; a hash mismatch fails startup.
- Every tool response uses the common envelope (below) and is size/row bounded.

## Common tool output envelope

```json
{
  "tool_name": "inspect_schema_catalog",
  "tool_version": "1.0.0",
  "tenant_id": "uuid",
  "analysis_id": "uuid",
  "status": "ok|partial|unavailable|rejected|error",
  "observed_at": "RFC3339-UTC",
  "source_ref": {"kind": "database", "profile_id": "uuid", "server_version": "18.7"},
  "data": {},
  "warnings": [],
  "input_hash": "sha256",
  "output_hash": "sha256"
}
```

## Versioning

- Bodies carry an explicit schema version; additive fields bump minor, removals/renames
  bump major and require an ADR plus contract tests.
- Generated TypeScript/Python clients are produced from these contracts; never hand-edited.