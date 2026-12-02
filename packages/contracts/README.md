# Generated Contracts — `packages/contracts`

Versioned JSON Schema (draft 2020-12) source-of-truth for the shared API/MCP
payloads. These schemas are the single source of truth; the Python access module
and hash manifest under `generated/` are produced from them and MUST NOT be
hand-edited.

## Layout

- `schemas/` — one self-contained `*.schema.json` per payload. Every schema is a
  closed object (`additionalProperties: false`) and carries an explicit
  `version`. `tenant_id`/`actor_id` are derived server-side and are never part
  of a client request body.
- `generated/contracts.py` — typed loader (`SCHEMA_NAMES`, `SCHEMA_SHA256`,
  `load_schema`).
- `generated/manifest.json` — per-schema `$id` and canonical SHA-256 for drift
  detection.

## Schemas

| File | Payload |
|---|---|
| `analysis-request.schema.json` | `POST /analyses` body |
| `analysis-response.schema.json` | `GET /analyses/{id}` body |
| `finding.schema.json` | A deterministic risk finding (FR-041/FR-042) |
| `evidence.schema.json` | A typed evidence record |
| `tool-output-envelope.schema.json` | Common MCP tool output envelope |

## Regenerate / verify

```bash
uv run python scripts/ci/gen_contracts.py            # regenerate generated/
uv run python scripts/ci/gen_contracts.py --check    # fail on drift (CI)
```

The generator is deterministic and standard-library only. Additive fields bump
the schema `version` minor; removals/renames bump major and require an ADR plus
contract tests. Generated TypeScript clients are a follow-on and are not emitted
by this slice.