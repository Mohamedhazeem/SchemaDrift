# Contributing

Thank you for contributing to SchemaDrift. This document covers the workflow and the
non-negotiable rules. The binding engineering contract is `docs/constitution.md`; the
agent execution guide is `AGENTS.md`.

## Prerequisites and pinned toolchain

Pin versions; do not use floating `latest` tags.

- **Spec Kit 1.4.5** — pin the CLI installation and use its currently installed
  command/skill names (the hyphenated `/speckit-*` form).
- **uv** for Python dependency and toolchain management; commit `uv.lock`.
- **Python 3.13.17** (`.python-version`), **Node.js 24 LTS** (`.nvmrc`), **PostgreSQL 18.7**.
- Framework pins: Next.js 16.4.6, FastAPI 0.163.1, LangGraph 1.2.24, Pydantic 2.14.4,
  Psycopg 3.3.9, MCP Python SDK 2.3.0. React and React DOM are pinned together at 19.3.1.

## Workflow

1. Work on one Spec Kit task or one small vertical slice at a time.
2. Follow Clean Architecture and the dependency direction in `docs/architecture.md`.
   Domain modules must not import FastAPI, LangGraph, the MCP SDK, Psycopg/SQLAlchemy,
   Next.js, or vendor SDKs.
3. Keep deterministic parsing, rules, risk classification, permissions, SQL generation,
   and evidence validation outside the LLM.
4. Commit in small, independently reviewable commits along logical boundaries.

## Commit messages

Use **Conventional Commits** (for example `feat:`, `fix:`, `docs:`, `test:`, `chore:`),
with a short imperative subject and a body explaining the change when needed. Do not
bundle unrelated changes into one commit.

## Tier-0 protected assets

The following are Tier-0 protected and must not be modified without explicit human
confirmation and a recorded ADR:

- `constitution.md`, `.specify/memory/constitution.md`, and the `AGENTS.md`
  security/startup rules.
- `apps/api/src/schemadrift/security/approval*`, tenant authorization, the database
  credential broker, and production read-only connector policies.
- `tests/security/`, `evals/golden/`, metric thresholds, and `scripts/ci/` enforcement.
- Migration history already used by a shared environment.

If a change would touch a Tier-0 asset, add a dependency, provider, network destination,
permission, model, database extension, or cost budget, stop and request human review with
an ADR.

## Prohibited changes

- No arbitrary SQL execution endpoint, shell/code execution tool, production write
  credential, or tool that can run production DDL.
- No `EXPLAIN ANALYZE`; production inspection is `EXPLAIN (FORMAT JSON)` only.
- No secrets, DSNs, tokens, or unredacted sensitive SQL in code, tests, logs, or traces.
- Do not hand-edit generated clients or schemas; update the source schema and its
  regeneration command.

## Verification before opening a pull request

Run the relevant subset of the gate from repository root:

```bash
uv sync --all-groups
uv run ruff check apps/api apps/mcp packages/python
uv run ruff format --check apps/api apps/mcp packages/python
uv run mypy apps/api/src apps/mcp/src packages/python/src
uv run pytest -q
uv run python scripts/ci/check_migrations.py
uv run python scripts/ci/check_no_production_write_tools.py
uv run python scripts/ci/check_docs.py
cd apps/web && npm ci && npm run lint && npm run typecheck && npm run test -- --run && npm run build
```

Do not suppress, skip, loosen, or rewrite a failing test to make CI green. If two
focused fixes fail, stop and report the evidence and options.

## Review

All contributions are reviewed by a maintainer. A change is complete only when the
acceptance criteria are met, tests pass, and the diff contains no unrelated files, policy
relaxation, lockfile drift, or speculative dependency.