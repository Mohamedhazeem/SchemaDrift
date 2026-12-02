# SchemaDrift — Implementation Plan and Verification Gates

**Delivery strategy:** Vertical slices, contract-first, security controls before autonomous capability.  
**Assumption:** The engineer orchestrates an agentic coding tool and reviews every diff; the coding agent does not own product/security decisions.

## 1. Delivery principles

- Build one end-to-end thin slice before adding breadth.
- Keep the API, MCP server and sandbox runner in one monorepo but run them with separate processes/credentials.
- Implement deterministic parser/rules and tenant security before enabling an LLM.
- Start with synthetic fixtures and local PostgreSQL. Add external target database access only after the read-only permission suite passes.
- Use mock model/provider adapters in ordinary CI. Paid model evaluations are opt-in with a hard spend cap.
- Do not add pgvector, external reranking, Kafka, Redis, microservices, multi-region deployment or generalized agent memory without benchmark/operational evidence and an ADR.
- Complete each Spec Kit slice, run `/speckit-converge`, review the diff, and only then start the next slice. Run a final convergence pass after the whole feature.

## 2. Phase plan

| Phase | Deliverable | Verification gate | Stop condition |
|---|---|---|---|
| 0. Constitution and product spec | Root `constitution.md`, `.specify/memory/constitution.md`, `AGENTS.md`, feature `spec.md`, open questions resolved | Agent can restate scope; all stories have Gherkin criteria; architecture/security conflicts resolved | Do not plan while critical product decisions remain ambiguous |
| 1. Repository scaffold and contracts | Monorepo folders, pinned runtime/toolchain, Python/TS lint/test setup, CI skeleton, health endpoints, OpenAPI/JSON Schema contracts | Clean install from lockfiles; API/web smoke; architecture import tests pass; no secrets committed | No feature logic until reproducible scaffold works |
| 2. Identity and tenant foundation | OIDC adapter, users/memberships, tenant-aware repositories, RLS migrations, object-storage interface | Automated Tenant A/B attacks across REST, DB repositories, cache and checkpoint paths all deny cross-tenant access | Any isolation bypass blocks all next phases |
| 3. Deterministic migration ingestion | Upload validation, content hash, PostgreSQL parser adapter, statement spans, version support diagnostics | Parser golden suite passes; malicious upload/archive tests pass; unsupported syntax fails closed | No DB credentials/tooling until parser/input boundaries pass |
| 4. Rule engine and evidence schema | Versioned rule catalog, object/dependency graph, severity/status, reversibility and evidence verifier | All 60 migration fixtures have expected rules/status; no rule can infer safety from missing evidence | Do not use LLM to fill deterministic rule gaps |
| 5. Read-only database inspector | Target connection broker, role audit, fixed catalog queries, table/index/constraint metadata | Integration test proves role cannot INSERT/UPDATE/DELETE/DDL; DB connection egress tests and query timeouts pass | No arbitrary SQL tool, no `EXPLAIN ANALYZE` |
| 6. Repository and runbook retrieval | Pinned GitHub read-only snapshot or safe ZIP import, secret scanning, symbol index, FTS/BM25 runbook search | Recall@5 targets pass separately for symbols and runbooks; path/commit attribution is exact; adversarial archive tests pass | Do not introduce embeddings without retrieval benchmark evidence |
| 7. MCP tool boundary | At least 5 read-only tools with Pydantic contracts, auth scopes, pinned tool manifest and audit logs | Unauthorized/wrong-tenant calls rejected at MCP server; modified tool hash prevents startup | No sandbox or GitHub write tools until the boundary passes |
| 8. Agent orchestration | LangGraph Plan/Act/Reflect/Report, typed state, retry limits, model adapter and deterministic report assembly | Three representative multistep scenarios pass; bounded call/retry counts; mocked provider timeout/fallback works | No approval or external side effect until the graph is replayable |
| 9. HITL and durable checkpoint | Tier-2 sandbox approval, Tier-3 GitHub approval, checkpoint RLS, resume and idempotency | Pause Monday/restart/resume later test passes; reject/expire/payload-change/duplicate-click tests pass; API direct approval UPDATE/DELETE is denied and worker has EXECUTE-only transition access | A single approval bypass blocks release |
| 10. Sandbox execution | Disposable synthetic fixture DB, constrained migration policy, plain EXPLAIN plan capture, cleanup reaper | Sandbox cannot reach production; unsafe statements rejected; crash/reaper test leaves zero resources beyond TTL | Do not use sanitized production dumps until separate privacy approval |
| 11. Evaluation and observability | Retrieval, citation, scenario/recovery and operational evaluation; OTel/Langfuse; CI gates | Recall@5 ≥ 0.85 combined; citation precision ≥ 0.95; task success ≥ 90%; unsafe blocking = 100% | No unmeasured claims in README/demo |
| 12. GitHub draft action and deployment | GitHub App read-only repo ingestion; Tier-3 draft draft PR; public demo deploy and docs | Draft PR only occurs after interrupt/resume; no duplicate side effect; demo seeded; security suite passes in deployment | Do not enable GitHub write scope before Tier-3 approval tests |

## 3. First implementation order (recommended)

Build a narrow complete path before broad integrations:

1. **Slice 0 — scaffold:** repo setup, formatter/linter/type checker, pytest, Next build, local Postgres Compose, health endpoints, lockfiles and CI.
2. **Slice 1 — local migration submission:** authenticated demo tenant, upload validation, hashing, immutable analysis row.
3. **Slice 2 — parser and baseline rules:** parse `DROP COLUMN`, `RENAME`, `ALTER TYPE`, index/constraint examples; show typed findings.
4. **Slice 3 — tenant-safe report:** evidence/finding schema, RLS, UI report, cross-tenant tests.
5. **Slice 4 — source references:** sample repo snapshot and symbol/FTS index; evidence with path/line/commit.
6. **Slice 5 — target DB read-only inspector:** fixed catalog templates, grants audit, optional `pg_stat_statements`, partial status handling.
7. **Slice 6 — LangGraph:** bounded plan/act/reflect; mocked MCP/model; full deterministic report.
8. **Slice 7 — approval/checkpoint:** restart-safe Tier-2/Tier-3 state transitions; no GitHub write until passed.
9. **Slice 8 — sandbox:** synthetic DB only; controlled DDL and plain EXPLAIN; TTL cleanup.
10. **Slice 9 — live model and GitHub:** configure primary/fallback model; redact/verify output; read-only repo import and Tier-3 PR action.
11. **Slice 10 — evaluation/deploy:** benchmark CI, traces, security scanning, live demo seed, runbook and 3-minute recording.

## 4. Spec Kit usage per phase

Constitution and agent instructions are project-wide and established once. A feature gets its own spec/plan/tasks. This package pins Spec Kit 1.4.5; its documented GitHub Copilot skills use the hyphenated `/speckit-*` names below. Other agent integrations may expose different invocation syntax. Use the names generated by the pinned CLI, and do not mix command names from another Spec Kit release.

For this feature, run one skill at a time and review its changes:

```text
/speckit-constitution
/speckit-specify
/speckit-clarify
/speckit-plan
/speckit-checklist
/speckit-tasks
/speckit-analyze
/speckit-implement
/speckit-converge
```

- `/speckit-constitution`: once for the repository; compare generated output with root `constitution.md` and keep the two copies synchronized.
- `/speckit-specify`: use `specs/001-schema-migration-guardian/spec.md` as source content. This is what/why, not a place to rewrite the technology stack.
- `/speckit-clarify`: resolve all items in the spec's Open Decisions section and any new ambiguity. Update the spec with accepted answers.
- `/speckit-plan`: use this architecture document and `SETUP.md` as technical constraints; the generated feature plan must not override security boundaries.
- `/speckit-checklist`: generate requirements/security/reliability checklists and resolve every P0/P1 item before coding.
- `/speckit-tasks`: split into small dependency-ordered slices. Every task names the files/layers, tests and acceptance criteria.
- `/speckit-analyze`: look for spec-plan-task contradictions, missing requirements, duplicate work and constitution violations. Fix all critical/high findings.
- `/speckit-implement`: execute only one logical slice at a time; inspect diff and run gates before proceeding.
- `/speckit-converge`: run after each completed slice and again at feature completion to check code/spec/plan/tasks consistency.

## 5. Verification checklist by concern

### Product and UX

- A first-time developer can submit a migration without reading internal docs.
- Every finding has an explanation, severity, status, evidence links and next action.
- The UI distinguishes “not inspected”, “unavailable”, “no match found”, “not applicable” and “safe under inspected evidence”.
- Approval screen exposes exact side effect and action hash; no hidden approve button.

### Database correctness

- Parser dialect/version is pinned and stored with result.
- Catalog metadata and query telemetry use separate data sources/observation windows.
- `reltuples` is labelled approximate; no table-wide production count scans.
- Lock classification follows verified PostgreSQL versioned rules.
- `CREATE INDEX CONCURRENTLY` is not assumed to be transaction-safe or cost-free.
- `EXPLAIN ANALYZE` is absent from every code path and tool schema.

### Security

- No production write tool, credential, role, route or MCP capability exists.
- All tenant-owned rows and checkpoint rows are tenant-filtered/RLS-protected.
- All tool calls enforce tenant, actor, scope, tier and action-hash policy server-side.
- No model/repository text can become SQL, shell command, URL, file path or authorization policy.
- Sandbox has no production network route and cleanup is tested after worker crash.

### Agent and model

- LLM planner can only choose among server-authorized tools.
- Tool inputs/outputs validate against strict schemas.
- Retry and reflection loops are bounded.
- Fallback preserves graph state and cannot expand permissions/budgets.
- Invalid evidence IDs and unsupported claims are rejected.

### Operations

- Every analysis has a correlation ID and structured status.
- Cost, latency, tool failures and sandbox resource use are visible.
- Pending approvals expire; checkpoint and sandbox cleanup run independently.
- Backups, schema migrations, secret rotation and incident response are documented.

## 6. Definition of release candidate

A release candidate is eligible only when:

- The MVP acceptance criteria in `spec.md` are implemented and reviewed.
- The security release checklist in `docs/security.md` passes.
- The evaluation release thresholds in `docs/evaluation.md` pass.
- No critical/high `/speckit-analyze` findings remain.
- Actual metrics and limitations are in `docs/portfolio.md` and README.
- A reviewer can reproduce the demo from a clean environment using `SETUP.md`.
- The final 3-minute demo shows at least one caught destructive migration, evidence, unknown/coverage labeling, safe alternative, sandbox result, and a human approval gate.
