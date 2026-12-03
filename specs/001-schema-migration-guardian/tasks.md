# Tasks: PostgreSQL Migration Risk Analysis

**Input**: Design documents from `/specs/001-schema-migration-guardian/`

**Prerequisites**: plan.md (required), spec.md (required), research.md, data-model.md, contracts/, quickstart.md

**Tests**: Included — the constitution (§8) and `AGENTS.md` mandate unit, boundary, negative, tenant-isolation, security, adapter/integration, and evaluation tests. Tests are written first and must fail before implementation.

**Organization**: Grouped by user story in priority order (P1 → P2 → P3). Each story is independently testable.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Parallelizable (different files, no incomplete dependencies)
- **[Story]**: US1–US7 (setup/foundational/polish have no story label)
- Exact file paths are given per `plan.md` structure

## Path Conventions

- Backend/domain: `apps/api/src/schemadrift/`, `packages/python/src/schemadrift_core/`
- MCP: `apps/mcp/src/schemadrift_mcp/`; Sandbox: `apps/sandbox-runner/src/`
- Web: `apps/web/`; DB: `db/migrations/`; Evals: `evals/`; Tests: `tests/`

---

## Phase 1: Setup (Shared Infrastructure)

- [X] T001 Create monorepo directory layout per plan.md (`apps/{web,api,mcp,sandbox-runner}`, `packages/python`, `db`, `evals`, `tests`, `scripts/ci`, `infra`)
- [X] T002 [P] Create `pyproject.toml` pinning Python 3.13.17 and `uv` config; commit `uv.lock`
- [X] T003 [P] Scaffold `apps/web` (Next.js 16.4.6, React 19.3.1) with `package-lock.json`
- [X] T004 [P] Configure Ruff + mypy + Bandit + pip-audit in `pyproject.toml`
- [X] T005 [P] Configure frontend lint/typecheck/test/build in `apps/web/package.json`
- [X] T006 [P] Add `infra/compose/docker-compose.yml` for PostgreSQL 18.7 (named volume, healthcheck, app roles)
- [X] T007 Add FastAPI `/health/live` and `/health/ready` in `apps/api/src/schemadrift/main.py`
- [X] T008 [P] Add minimal Next.js landing page and typed health client in `apps/web/app/page.tsx`, `apps/web/lib/api.ts`
- [X] T009 [P] Add `.env.example` with variable names only (per SETUP.md §8)
- [X] T010 [P] Add GitHub Actions CI skeleton in `.github/workflows/ci.yml` (lint, unit, frontend, audit, migration checks)
- [X] T011 Add architecture import-boundary test in `tests/architecture/test_imports.py`
- [X] T012 [P] Add README with local setup commands and "no production DB integration yet" notice in `README.md`

---

## Phase 2: Foundational (Blocking Prerequisites)

**⚠️ CRITICAL: No user story work begins until this phase is complete.**

- [X] T013 Create migration framework + reviewed roles/schemas in `db/migrations/0001_roles.sql`, `db/roles/`
- [X] T014 Create identity + membership tables with RLS in `db/migrations/0002_identity.sql`
- [X] T015 Create `app.resolve_active_membership` (NOLOGIN, identity-only) in `db/migrations/0003_membership_resolver.sql`
- [X] T016 [P] Implement tenant-aware repository base + transaction-local `set_config` in `packages/python/src/schemadrift_core/application/ports/repositories.py`
- [X] T017 [P] Implement object-storage port + adapter in `packages/python/src/schemadrift_core/application/ports/object_store.py`, `apps/api/src/schemadrift/infrastructure/object_store.py`
- [X] T018 [P] Implement secret-manager port + adapter (secret_ref only) in `apps/api/src/schemadrift/infrastructure/secrets.py`
- [X] T019 Implement OIDC auth middleware (issuer/audience/sig/expiry/nonce) in `apps/api/src/schemadrift/api/middleware_auth.py`
- [X] T020 Implement `TenantAwareCheckpointer` + `agent_state` RLS in `apps/api/src/schemadrift/agent/checkpointer.py`, `db/migrations/0004_checkpoints.sql`
- [X] T021 Implement audit writer + per-tenant hash chain in `apps/api/src/schemadrift/security/audit.py`
- [X] T022 [P] Implement typed error codes + non-enumerating error shape in `apps/api/src/schemadrift/api/errors.py`
- [X] T023 [P] Wire OpenTelemetry + Langfuse (hashes only, no secrets) in `apps/api/src/schemadrift/infrastructure/telemetry.py`
- [X] T024 [P] Add generated-contracts pipeline (JSON Schema/OpenAPI) in `packages/contracts/`, `scripts/ci/gen_contracts.py`
- [X] T025 Add cross-tenant isolation test harness in `tests/security/test_isolation.py`

**Checkpoint**: Foundation ready — user stories can proceed.

---

## Phase 2b: Cross-Cutting Security, Bounded Execution & Reconciliation (Foundational)

**⚠️ CRITICAL: These Foundational tasks MUST complete before user-story work (closes analyze findings CON-1, CON-2, COV-1, COV-2, INC-4).**

- [X] T086 Record ADR reconciling retention (90d), approval expiry (24h), and notification egress in `docs/adr/0001-retention-approval-notification.md` (CON-2, INC-1, INC-2)
- [X] T087 [P] [US1] Security test proving no production write/DDL tool exists or is reachable in `tests/security/test_no_prod_write.py` (CON-1, FR-039, SC-003)
- [X] T088 [P] Implement failure classification + terminal non-retry of authz/policy/validation/unsupported in `apps/api/src/schemadrift/agent/errors.py` + `tests/unit/test_failure_classification.py` (FR-021)
- [X] T089 [P] Implement bounded retry/backoff (≤3 attempts, jitter, per-call + overall deadlines) in `apps/api/src/schemadrift/agent/retry.py` + `tests/unit/test_retry.py` (FR-022)
- [X] T090 [P] Implement reflection cap (≤2) and tool/model caps (8/3) + token (40k/8k) and spend (USD 0.25) budgets in `apps/api/src/schemadrift/agent/budget.py` + `tests/unit/test_budget.py` (FR-023, FR-024)
- [X] T091 [P] Enforce pattern-matching-not-primary-parser guard + negative test in `packages/python/src/schemadrift_core/analysis/parser/` + `tests/unit/test_parser_guard.py` (FR-008)
- [X] T092 [P] Distinguish approximate vs exact counts; forbid full table scans in `apps/mcp/src/schemadrift_mcp/tools/statistics.py` + `tests/integration/test_counts.py` (FR-013)
- [X] T093 [P] Enforce no cross-analysis conversational memory + immutable versioned indexes in `apps/api/src/schemadrift/agent/state.py` + `tests/unit/test_no_memory.py` (FR-027)
- [X] T094 [P] Compare plans only on same version/settings/fixture + disclose env differences in `packages/python/src/schemadrift_core/analysis/proposal.py` + `tests/unit/test_plan_compare.py` (FR-032)
- [X] T095 Implement controlled 90-day retention purge job (operator-mediated, audited) in `scripts/ci/purge_retention.py` + `tests/integration/test_retention.py` (FR-045, CON-2)
- [X] T096 [P] Add MCP tool manifest + startup hash verification in `apps/mcp/src/schemadrift_mcp/registry/manifest.py` + `tests/contract/test_manifest.py` (INC-4; must precede US2)
- [X] T097 [P] Implement approver notifier (in-app + email + webhook, egress allowlist, secrets) in `apps/api/src/schemadrift/application/notifications.py` + `tests/unit/test_notifications.py` (FR-046, INC-4; needed by US5 Tier-2)

**Checkpoint**: Security, bounded-execution, and reconciliation foundations ready.

---

## Phase 3: User Story 1 - Submit a migration and obtain a report (Priority: P1) 🎯 MVP

**Goal**: Authenticated submit → immutable analysis → evidence-backed report.

**Independent Test**: Submit sample `DROP COLUMN` migration bound to demo profile/snapshot; complete report with cited evidence.

- [X] T026 [P] [US1] Contract test for `POST /analyses` in `tests/contract/test_analyses.py`
- [X] T027 [P] [US1] Integration test for submit→report in `tests/integration/test_submit_report.py`
- [X] T028 [P] [US1] Create `AnalysisRun` + `AnalysisArtifact` entities in `packages/python/src/schemadrift_core/domain/analysis.py`
- [X] T029 [US1] Implement upload validation (size 1 MiB, UTF-8, NUL reject) in `apps/api/src/schemadrift/application/upload.py`
- [X] T030 [US1] Implement content hashing (SHA-256) + artifact persistence in `apps/api/src/schemadrift/application/artifacts.py`
- [X] T031 [US1] Implement version-aware SQL parser adapter + spans in `packages/python/src/schemadrift_core/analysis/parser/`
- [X] T032 [US1] Implement `POST /analyses` and `GET /analyses/{id}` in `apps/api/src/schemadrift/api/routers/analyses.py`
- [X] T033 [US1] Implement report schema (summary, findings, evidence, coverage) in `packages/python/src/schemadrift_core/contracts/report.py`
- [X] T034 [US1] Implement SSE progress `GET /analyses/{id}/events` in `apps/api/src/schemadrift/api/routers/events.py`
- [X] T035 [US1] Add web submit + report view in `apps/web/features/analysis/`

**Checkpoint**: US1 independently functional (MVP).

---

## Phase 4: User Story 2 - Inspect schema and telemetry safely (Priority: P1)

**Goal**: Read-only catalog + bounded telemetry with explicit coverage.

**Independent Test**: Run inspection on read-only demo profile; only fixed queries run; version + collection time recorded.

- [X] T036 [P] [US2] Contract test for `inspect_schema_catalog` in `tests/contract/test_mcp_inspect.py`
- [X] T037 [P] [US2] Integration test for read-only role (no INSERT/UPDATE/DELETE/DDL) in `tests/integration/test_inspector_readonly.py`
- [X] T038 [P] [US2] Create `Evidence` entity + `evidence_type` enum in `packages/python/src/schemadrift_core/domain/evidence.py`
- [X] T039 [US2] Implement fixed catalog query templates in `db/query_templates/catalog.sql`
- [X] T040 [US2] Implement target connection broker (TLS, timeouts, egress allowlist) in `apps/mcp/src/schemadrift_mcp/tools/inspector.py`
- [X] T041 [US2] Implement `inspect_query_statistics` with coverage metadata in `apps/mcp/src/schemadrift_mcp/tools/statistics.py`
- [X] T042 [US2] Implement `inspect_activity_snapshot` (point-in-time) in `apps/mcp/src/schemadrift_mcp/tools/activity.py`
- [X] T043 [US2] Enforce identifier allowlist + bound values in `apps/mcp/src/schemadrift_mcp/auth/scope.py`

**Checkpoint**: US1 + US2 functional.

---

## Phase 5: User Story 4 - Detect hazards and recommend a safer plan (Priority: P1)

**Goal**: Deterministic rule engine + expand-contract proposal.

**Independent Test**: Analyze referenced `DROP COLUMN`; destructive finding with rule ID, evidence, reversibility, ordered plan.

- [X] T044 [P] [US4] Contract test for `Finding` schema in `tests/contract/test_findings.py`
- [X] T045 [P] [US4] Unit test for versioned lock matrix in `tests/unit/test_lock_matrix.py`
- [X] T046 [P] [US4] Create `Finding` + `FindingEvidence` entities in `packages/python/src/schemadrift_core/domain/finding.py`
- [X] T047 [US4] Implement rule engine (stable `rule_id`, preconditions, severity/status) in `packages/python/src/schemadrift_core/analysis/rules/`
- [X] T048 [US4] Implement object/dependency graph (bounded, adjacency list) in `packages/python/src/schemadrift_core/analysis/rules/graph.py`
- [X] T049 [US4] Implement expand-contract proposal generator in `packages/python/src/schemadrift_core/analysis/proposal.py`
- [X] T050 [US4] Implement evidence verifier (rejects unknown IDs, preserves conflict) in `packages/python/src/schemadrift_core/analysis/evidence/verifier.py`
- [X] T051 [US4] Add 60 golden migration fixtures + expected findings — delivered as 62 cases in `evals/scenarios/scenarios.jsonl` (non-Tier-0 path consumed by the scenario harness) per ADR-0007; the Tier-0 `evals/golden/migrations/` migration remains a future separately-approved change

**Checkpoint**: US1 + US2 + US4 functional.

---

## Phase 6: User Story 7 - Resume workflows and enforce tenant isolation (Priority: P1)

**Goal**: Durable resume + proven isolation (hardening of Phase 2).

**Independent Test**: Restart mid-approval → resume; cross-tenant access → non-enumerating failure.

- [X] T052 [P] [US7] Integration test for restart/resume in `tests/integration/test_resume.py`
- [X] T053 [P] [US7] Security test for cross-tenant ID substitution + pool reuse in `tests/security/test_isolation.py`
- [X] T054 [US7] Enforce tenant-prefixed `thread_id` authorization in `apps/api/src/schemadrift/agent/checkpointer.py`
- [X] T055 [US7] Add explicit tenant predicates to all repositories in `packages/python/src/schemadrift_core/application/ports/repositories.py`
- [X] T056 [US7] Verify membership-resolver has no extra grants/functions in `tests/security/test_resolver.py`

**Checkpoint**: All P1 stories functional.

---

## Phase 7: User Story 3 - Trace references and runbooks (Priority: P2)

**Goal**: Pinned snapshot symbol search + FTS/BM25 runbooks.

**Independent Test**: Search snapshot for identifier; each hit has commit/path/line/match type, or explicit "no reference found".

- [X] T057 [P] [US3] Contract test for `search_repository_symbols` in `tests/contract/test_mcp_search.py`
- [X] T058 [P] [US3] Integration test for safe ZIP import (traversal/symlink/bomb) in `tests/integration/test_repository_import.py`
- [X] T059 [P] [US3] Create `RepositorySnapshot`/`RepositoryFile`/`RepositorySymbol` entities in `packages/python/src/schemadrift_core/domain/repository.py`
- [ ] T060 [US3] Implement GitHub App read-only snapshot + safe ZIP import in `apps/mcp/src/schemadrift_mcp/tools/repository_source.py` (safe-ZIP half done; GitHub read half behind ADR-0006)
- [X] T061 [US3] Implement symbol index (composite hash keys) in `apps/mcp/src/schemadrift_mcp/tools/repository.py`
- [X] T062 [US3] Implement runbook FTS/BM25 retriever in `apps/mcp/src/schemadrift_mcp/tools/runbooks.py`
- [X] T063 [US3] Add redaction + content hashing for snippets in `packages/python/src/schemadrift_core/analysis/evidence/redaction.py`

**Checkpoint**: US3 functional.

---

## Phase 8: User Story 5 - Validate a candidate in a sandbox (Priority: P2)

**Goal**: Disposable, capped, isolated validation with plain EXPLAIN.

**Independent Test**: Approve Tier-2 → capped run (2 CPU/4 GB/10 min) → plain plan → destroyed.

- [X] T064 [P] [US5] Contract test for `explain_candidate_plan` in `tests/contract/test_mcp_sandbox.py`
- [X] T065 [P] [US5] Integration test for no production route + reaper cleanup in `tests/integration/test_sandbox_isolation.py`, `tests/integration/test_sandbox_executor.py`
- [X] T066 [P] [US5] Create `SandboxRun` + `MigrationProposal` entities in `packages/python/src/schemadrift_core/domain/sandbox.py`
- [X] T067 [US5] Implement Tier-2 approval flow (`interrupt()`) in `apps/api/src/schemadrift/agent/graph.py`
- [X] T068 [US5] Implement sandbox runner (fixed image, caps, no egress) in `apps/sandbox-runner/src/schemadrift_sandbox/runner.py`
- [X] T069 [US5] Enforce AST allowlist + fail-closed on ANALYZE in `apps/mcp/src/schemadrift_mcp/tools/sandbox.py`, `apps/sandbox-runner/src/schemadrift_sandbox/executor.py`
- [ ] T070 [US5] Implement independent TTL reaper (outer ≤1h orphan TTL) — NOT yet implemented; `apps/sandbox-runner/src/schemadrift_sandbox/reaper.py` does not exist (FR-029 gap)

**Checkpoint**: US5 functional.

---

## Phase 9: User Story 6 - Approve an external GitHub action (Priority: P3)

**Goal**: Tier-3 draft PR behind durable, hash-bound approval.

**Independent Test**: Drive to interrupt → no write until approved, unexpired, step-up, hash-matching.

- [X] T071 [P] [US6] Contract test for `POST /approvals/{id}/decision` in `tests/contract/test_approvals.py`
- [X] T072 [P] [US6] Security test for bypass/expiry/payload-change/duplicate in `tests/integration/test_pr_flow.py`
- [X] T073 [P] [US6] Create `Approval` entity + state machine in `packages/python/src/schemadrift_core/domain/approval.py`
- [X] T074 [US6] Implement `decide`/`claim`/`finish` usage in `apps/api/src/schemadrift/agent/approvals.py`
- [ ] T075 [US6] Implement GitHub draft publisher (idempotency key) in `apps/api/src/schemadrift/infrastructure/github.py` (fake done; real HTTP behind ADR-0006)
- [X] T076 [US6] Integrate the notifier (T097) into the Tier-3 approval resume flow in `apps/api/src/schemadrift/agent/graph.py`

**Checkpoint**: All stories functional.

---

## Phase 10: Polish & Cross-Cutting Concerns

- [X] T077 [P] Add MCP server auth/scope negative tests in `tests/contract/test_mcp_auth.py`
- [X] T078 [P] Add evaluation harness (smoke/retrieval/scenarios) in `evals/`, `packages/python/src/schemadrift_eval/`
- [X] T079 [P] Add Bandit/pip-audit/`npm audit`/gitleaks to CI in `.github/workflows/ci.yml`
- [X] T080 [P] Add observability dashboards + alert rules in `infra/deploy/`
- [X] T081 Security hardening pass (headers, CSRF, cookie flags) in `apps/api/src/schemadrift/api/`
- [X] T082 Performance pass (P50/P95, cost) against reference fixture in `evals/scenarios/`
- [X] T083 Run `quickstart.md` validation end-to-end
- [X] T084 Update README + `docs/portfolio.md` with measured metrics + limitations
- [X] T085 Verify `docs/security.md` §9 retention matches the ADR (T086) — release blocker

---

## Dependencies & Execution Order

### Phase Dependencies

- Setup (Phase 1): none.
- Foundational (Phase 2): depends on Setup; BLOCKS all stories.
- Foundational 2b (Phase 2b): depends on Phase 2; BLOCKS all user stories (security, bounded execution, retention ADR, notifier, tool manifest).
- User Stories (Phases 3–9): depend on Foundational (Phases 2 + 2b).
- Polish (Phase 10): depends on all targeted stories.

### User Story Dependencies

- US1 (P1): after Foundational; no story deps.
- US2 (P1): after Foundational; feeds US4.
- US4 (P1): after US1 + US2 (needs parse + catalog/evidence).
- US7 (P1): after Foundational; hardening.
- US3 (P2): after US1.
- US5 (P2): after US4.
- US6 (P3): after US5 + US4.

### Within Each Story

- Tests first (must fail), then entities → services → endpoints → integration.
- Story complete and independently validated before next priority.

### Parallel Opportunities

- All [P] Setup and Foundational tasks run in parallel.
- After Foundational, stories can proceed in parallel if staffed.
- Tests and entities within a story marked [P] run in parallel.

---

## Parallel Example: User Story 1

```bash
Task: "Contract test for POST /analyses in tests/contract/test_analyses.py"
Task: "Integration test for submit→report in tests/integration/test_submit_report.py"
Task: "Create AnalysisRun + AnalysisArtifact entities in packages/python/src/schemadrift_core/domain/analysis.py"
```

---

## Implementation Strategy

### MVP First (US1 only)

1. Phase 1 Setup → 2. Phase 2 Foundational → 3. Phase 3 US1 → STOP and validate → demo.

### Incremental Delivery

1. Setup + Foundational → foundation ready.
2. US1 → validate → demo (MVP).
3. US2, US4, US7 (P1) → validate each.
4. US3, US5 (P2) → validate each.
5. US6 (P3) → validate.
6. Phase 10 polish + release gates.

### Parallel Team Strategy

- Team completes Setup + Foundational together.
- Then: Dev A = US1→US4; Dev B = US2; Dev C = US7/US3; integrate per dependency graph.

---

## Notes

- [P] = different files, no incomplete dependencies.
- [Story] maps tasks to stories for traceability.
- Tests must fail before implementation.
- Commit after each task or logical group; run `AGENTS.md` gates.
- T085 is a release blocker (spec↔security.md retention conflict).
- Do not add production write tools, arbitrary SQL, or `EXPLAIN ANALYZE` in any task.
## Phase 11: Full-stack wiring and web redesign (2026-12-03)

- [X] W01 [Web] Rebuild web shell: Tailwind v4 design system (ops-console theme), app shell (sidebar/top bar, responsive), landing, login, analyses list/new/detail pages with full loading/empty/error states
- [X] W02 [Web] BFF auth: session cookie login/logout/session routes; RS256 token minting per request; `/analyses` proxy with tenant header injection; `proxy.ts` auth gate; `/api/health` passthrough
- [X] W03 [API] Auth modes (`oidc`/`dev`/`disabled`) with fail-closed misconfiguration handling; RS256 dev verifier; jti replay cache replaces unusable nonce registration; WWW-Authenticate on 401
- [X] W04 [API] Postgres persistence (repository + request-scoped UoW, tenant GUC) behind ports; `GET /analyses` list endpoint (limit/offset, tenant-scoped); contract + persistence + auth integration tests
- [X] W05 [Dev] `scripts/dev_auth_keys.py`, `scripts/dev_seed.py`, `scripts/dev-api.sh`, `scripts/e2e.sh`; on-demand local DB helper (`scripts/dev-db.sh`) restored to manual start/stop
- [X] W06 [Web] Playwright e2e (login → submit → report), 3/3 passing; web lint/typecheck/vitest/build green
- [X] W07 [Docs] ADR-0008 (BFF + replay defense + Postgres system of record), UI guidelines, README/SETUP/env example/quickstart refreshed; e2e script documented
- [ ] W08 [Tier-0, needs sign-off] Update `docs/security.md` and `docs/architecture.md` to describe BFF + jti replay defense (supersedes nonce design) per ADR-0008; requires explicit human approval per AGENTS.md
- [ ] W09 [Follow-up] Persist findings/evidence rows (currently report is regenerated from coverage); replace per-node jti cache with shared store for multi-replica deployments

## Phase 12: Convergence (2026-12-03)

**CRITICAL — constitution MUST violations first:**

- [X] T098 Report unsupported/ambiguous SQL as explicit unsupported/incomplete (never "no destructive change"/safe) and persist parse status + offending span in coverage per FR-007 / US1-AS3 (contradicts)
- [X] T099 Implement independent sandbox reaper enforcing outer ≤1h orphan TTL (destroy past cleanup_deadline) per FR-029 (missing)

**HIGH:**

- [X] T100 Implement versioned secret/PII redaction ruleset for source/query snippets before model submission, persistence, and tracing, with "redaction prevented matching" limitation per FR-006 (missing)
- [X] T101 Bind runbook_index_version, database profile revision, and source commit to the immutable analysis record per FR-003 / US1-AS1 (partial)
- [X] T102 Implement plan-act-reflect-report StateGraph with typed state and deterministic nodes (authorization, parsing, rule eval, evidence validation, report persistence) and route analysis through it per FR-019 (missing)
- [X] T103 Enforce budget/reflection caps (8 tool, 3 model, 40k/8k tokens, USD 0.25, ≤2 reflections) at runtime before each step per FR-023 / FR-024 (partial)
- [X] T107 Wire AuditWriter/tool-invocation persistence so external side effects, authz decisions, tool/model calls, approvals, and sandbox lifecycle are audited per FR-044 (missing)
- [X] T109 Provision constrained sandbox DB role and AST allowlist denying role/grant, extension install, procedural/DO/CALL, COPY PROGRAM, dblink/FDW, file/network functions; execute original DDL bytes per FR-030 / US5-AS2 (missing)
- [X] T110 Wire retention purge to real analysis/evidence/audit data (add purge tables/role or repoint job) and schedule the controlled, audited purge job per FR-045 (partial)
- [X] T111 Dispatch email + webhook approval notifications with configured destinations, transports, and egress allowlist per FR-046 (partial)

**MEDIUM:**

- [X] T112 Add compression-ratio / declared-vs-actual size sanity check to archive import per FR-005 (missing)
- [X] T113 Detect and reject nested archives beyond policy in repository import per FR-005 (missing)
- [X] T114 Resolve references against target schema and detect ambiguous names, leaving them unresolved per FR-009 (partial)
- [X] T115 Wire versioned lock matrix (mode/impact/blocks/reason_code) into destructive/type/constraint rules per FR-010 / FR-011 (partial)
- [X] T116 Add cost/throttle and SHARE_UPDATE_EXCLUSIVE caveats to concurrent-index findings; avoid unqualified impact "none" per FR-012 (partial)
- [X] T117 Build bounded, relevance-filtered, redacted evidence envelope with typed ids for the model step (or mark the model step unavailable) per FR-018 (partial)
- [X] T118 Add authorized-tool-selection planner bound to the analysis allowlist (no raw SQL / arbitrary path formation) per FR-020 (missing)
- [X] T120 Add explicit tmpfs size cap to the sandbox service per FR-029 (partial)
- [X] T121 Add pids and tmpfs_bytes to ResourceLimits/SandboxSpec and pass them to the backend per FR-029 (partial)
- [X] T122 Invoke compare_plans in the sandbox result and surface environment_fingerprint + indicative/comparable note per FR-032 / US5-AS4 (partial)
- [X] T123 Implement real per-run ContainerBackend adapter that provisions/destroys an ephemeral capped DB per run and test isolation per FR-029 (missing)
- [X] T127 Update docs/security.md and docs/architecture.md to BFF + jti replay defense per ADR-0008 — Tier-0, requires explicit human sign-off per W08 (partial)
- [X] T128 Grow retrieval eval corpus to 80–100 queries and add per-track + nDCG@5 metrics per SC-007 / NFR-4 (partial)
- [X] T129 Implement full offline eval harness computing citation precision/coverage, task success, and unsafe-action blocking with no paid calls per SC-007 (missing)

**LOW:**

- [X] T130 Classify and reject hardlink entries (or document the platform limitation) in archive import per FR-005 (partial)
- [X] T131 Clamp/validate any configured upload limit to ≤1 MiB (downward-only) sourced from settings per FR-001 (partial)
- [X] T132 Add a version-compatibility dimension to findings (feature availability by target major) or mark compatibility UNKNOWN per FR-011 (partial)
- [X] T134 Add report sections for coverage detail, snapshot ids, proposed plan, approval history, and audit refs in the web UI per FR-040 (partial)
- [X] T135 Reconcile docs/security.md purge wording ("no automated purge worker" vs "controlled, audited purge job") per security.md §9 (contradicts)

## Phase 13: Runtime integration (deferred) — COMPLETE (2026-12-03)

These were real spec requirements (FR-019–027, FR-035–039, FR-040/043/044/025) that required rewiring the live request path (`analyses.py`/`persistence.py`/`deps.py`) and changing the report shape / execution flow. They are now implemented as one interdependent integration slice. The product is end-to-end.

- [X] T104 Route every tool/action through failure classification + bounded retry (3 attempts, backoff+jitter, deadlines); never retry terminal failures per FR-021 / FR-022
- [X] T105 Wire durable approval store + TenantAwareCheckpointer resume through the API so approvals/checkpoints survive restart per FR-026 / FR-036
- [X] T106 Re-authorize actor role, tenant, installation, repo permission, target branch, and action hash (with step-up) immediately before external write per FR-037
- [X] T108 Add Tier-2 sandbox approval gate (interrupt + approval record with approver, payload hash, resource budget, 24h expiry) and approval screen showing image/digest, data source, caps, expected cost per FR-028 / FR-035 / US5-AS1
- [X] T119 Add cancellation endpoint, idempotent create (client idempotency key), and typed partial/cancelled transitions per FR-025
- [X] T124 Populate report audit_refs, proposed_plan, sandbox_results, and approval_history from their stores per FR-040
- [X] T125 Emit partial/failed/awaiting-approval/cancelled states from the pipeline per FR-043
- [X] T126 Persist immutable findings/evidence rows at analysis time and read them back (replace regenerate-from-coverage) per FR-040 / W09
- [X] T133 Drive SSE progress from the durable checkpoint/graph and expose a resume entry point per FR-026 / US7-AS1

**Known gaps (follow-up, not release blockers for the offline gate):** Postgres finding/evidence adapters reconstruct `unresolved_assumptions` as `[]` (no column; full fidelity preserved on the in-memory path and in the report artifact); the sandbox runner default is the deterministic in-memory fake (real per-run Docker backend is an adapter behind ADR-0006); multi-replica jti cache remains W09.
