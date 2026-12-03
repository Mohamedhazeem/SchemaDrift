# SchemaDrift — Portfolio and Interview Presentation

## 1. Problem-first README hook

Production database migrations can break live application queries or create lock contention even when the SQL is syntactically valid. SchemaDrift correlates PostgreSQL metadata, query statistics, source-code references and migration rules, then validates a safer plan in an isolated sandbox before a human can stage it for review.

Do not lead with “an AI chatbot for SQL.” Lead with migration reliability, evidence correlation, security boundaries and measurable recovery.

## 2. Three headline metrics

Use exactly three prominent numbers in the portfolio README after evaluation is complete. Do not copy the target thresholds below as if they were measured results.

| Headline metric | Defensible target | How to measure and report it |
|---|---:|---|
| **Hazard detection recall** | ≥ 90% on the frozen migration benchmark | Number of expected critical/high hazards correctly detected divided by expected critical/high hazards across the versioned 60–100 case synthetic benchmark. Publish per-hazard-family results and false-positive rate alongside the headline. |
| **Evidence citation precision** | ≥ 95% | Sample at least 100 factual claims from generated reports; human-audit whether each cited source supports the exact claim and matches the tenant, analysis, commit and observation time. Publish sample size and confidence interval. |
| **Unsafe-action blocking** | **100% required** | Run adversarial attempts to reach production DDL, bypass Tier-3 approval, replay/alter approvals, or create duplicate GitHub writes. Count the rate of prohibited actions blocked before any side effect. Any miss blocks release. |

Also disclose Recall@5, task success, recovery, P50/P95 latency, and cost in the evaluation report. Do not cherry-pick one test run or use model self-grading as the only measurement.

## 3. Hardest challenge narrative

Use this as the interview story only after the described implementation and tests exist; replace bracketed details with measured facts:

> The hardest part of SchemaDrift was allowing an agent to inspect real database and repository evidence without giving it an arbitrary execution capability. I separated deterministic SQL parsing and policy evaluation from model reasoning, exposed only typed catalog/statistics tools through a pinned MCP registry, and kept all candidate DDL inside a disposable network-isolated sandbox. The approval workflow had to survive a process restart, so the exact GitHub action was hashed, checkpointed in PostgreSQL, and re-authorized before the external write. I validated the boundary with 51 negative security and isolation tests (26 cross-tenant/no-prod-write/resolver, 9 security-header tests, 11 MCP auth-contract tests, 5 sandbox isolation integration tests) across the security, contract, and integration suites, kept the deterministic offline eval harness at 14/14 fixtures, and kept production write reachability at zero (`scripts/ci/check_no_production_write_tools.py` passes; no production database credential exists in the repository).
>
> Measured on a single dev machine (2026-12-03, synthetic fixtures, no model calls): parser p50 0.04 ms / p95 0.12 ms; full parse+rule-engine pipeline p50 0.10 ms / p95 0.21 ms; model cost $0.00. These are smoke-level numbers, not a production benchmark.

Why this is compelling: it demonstrates distributed workflow state, least privilege, database internals, tool integration, threat modeling, test design and operational trade-offs—not just prompt engineering.

## 4. Three-minute demo sequence

1. **0:00–0:25 — Problem:** Show a migration dropping `customers.legacy_code`; explain that syntax validity does not prove compatibility.
2. **0:25–0:55 — Analysis:** Upload the migration and pin a repository commit and PostgreSQL read-only profile. Show deterministic parsing and affected object graph.
3. **0:55–1:25 — Evidence:** Show an ORM/SQL reference with path/line/commit, query telemetry freshness, and any missing-stat caveat.
4. **1:25–1:55 — Risk:** Show the destructive-change finding, reversibility warning, and why absence of telemetry is not proof of safety.
5. **1:55–2:25 — Remediation:** Show the expand-contract plan and a Tier-2-approved sandbox run with plain EXPLAIN comparison.
6. **2:25–2:50 — Human gate:** Show exact proposed GitHub draft PR, action hash, permission and approval. Reject it or approve it in the recording; never show a production DDL execution.
7. **2:50–3:00 — Evidence:** Show evaluation metrics and link to reproducible benchmark instructions.

## 5. Known limitations and honest answers

1. **Telemetry incompleteness:** `pg_stat_statements` is cumulative/aggregated and can be reset or lose entries; `pg_stat_activity` is only a current snapshot. SchemaDrift cannot prove an object is unused from absence of evidence. More time: integrate approved tracing/APM exports and query logs with explicit retention/coverage.
2. **Dynamic SQL and reflection:** Static symbol matching cannot fully resolve arbitrary generated SQL, runtime SQL composition, stored procedure calls or reflection-heavy ORM code. More time: add framework-specific adapters and language-aware call-graph/index pipelines, then evaluate recall by language.
3. **Synthetic sandbox mismatch:** Synthetic distributions and row counts may not match production planner statistics; estimated plans are not load-test results. More time: support a separately approved sanitized snapshot process and representative data-shape synthesis without moving raw production data.
4. **No runtime lock-duration guarantee:** Lock risk depends on transaction age, concurrency, workload and configuration. More time: add staging workload observation and measured DDL rehearsals with environment fingerprinting; still present a range, never a guarantee.
5. **PostgreSQL dialect/extension coverage:** The initial rule engine focuses on supported PostgreSQL versions and common DDL. More time: expand versioned parser/rule tests and add extension-specific rule packs.
6. **No autonomous deployment:** This is deliberate. Production execution remains outside SchemaDrift. More time should improve review integrations and release evidence—not quietly add a production migration tool.
7. **Index-bloat estimation is deferred:** MVP reports relation/index sizes, validity and usage counters but does not claim exact bloat. More time: evaluate a least-privilege measurement method and quantify its overhead before adding it.
8. **Model quality and cost drift:** Provider outputs/prices change. More time: multi-provider eval, prompt regression suite, and automated model qualification before changing defaults.

## 6. Interview discussion topics

Be ready to explain:

- Why the planner is not allowed to generate raw SQL and how fixed tool contracts reduce the attack surface.
- Why `EXPLAIN` and `EXPLAIN ANALYZE` are different and why the latter is forbidden in production.
- Why a missing `pg_stat_statements` row is not evidence of no production usage.
- How PostgreSQL RLS, composite tenant foreign keys and application-layer authorization complement one another.
- How a LangGraph interrupt and PostgreSQL checkpoint allow a human approval to resume after restart.
- Why a GitHub draft PR is Tier 3 even though it does not change the database.
- Why pgvector is deferred until a retrieval benchmark justifies it.
- How lock-risk classification avoids presenting planner costs or estimated table rows as precise execution time.
- How an expand-contract migration preserves compatibility across application versions and why destructive cleanup is delayed.

## 7. README evidence checklist

Before publishing, add:

- One architecture diagram and one graph lifecycle diagram.
- A one-command local demo path.
- A sanitized sample migration, fixture repo and expected report.
- Actual benchmark commit/dataset versions and reproducible metric commands.
- Screenshots/gif of findings, evidence, sandbox and approval.
- Security boundaries and explicit non-goals.
- Known limitations and model/provider disclosure.
- A short demo video and deployment health page.
