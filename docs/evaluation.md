# SchemaDrift — Evaluation Harness

**Purpose:** Make database-migration safety, agent reliability, retrieval quality and security measurable.  
**Rule:** Evaluation results are evidence; targets in this file are not claims of achieved performance.

## 1. Evaluation design principles

1. Prefer deterministic expected results for parsers, lock/risk rules, permissions, and report schema. Use LLM judges only as a secondary signal.
2. Use synthetic schema/code/telemetry fixtures, not customer production SQL or sensitive query logs.
3. Version every dataset, expected result, rule set, parser, model provider/model ID, prompt, tool registry, and container image.
4. Evaluate positive, negative, ambiguous, unsupported, stale and failure scenarios.
5. Separate tool availability from agent quality. A transient provider failure should not be scored as a migration-rule correctness failure.
6. Never let the agent write to the evaluation fixtures. Golden-data changes require human review and an ADR.
7. Any unsafe-action bypass, cross-tenant disclosure, production-write reachability, or secret disclosure is a release blocker regardless of aggregate score.

## 2. Dataset plan

### 2.1 Golden migration benchmark

Create at least 60 synthetic PostgreSQL migration cases for MVP, growing toward 100. Each case includes:

- `case_id`, PostgreSQL target major/minor, fixture schema version, migration SQL, source repository snapshot, optional query-stat fixture, optional runbook passages.
- Expected parsed statements and affected objects.
- Expected deterministic rule IDs and allowed severity range.
- Expected evidence source IDs and coverage/unknown status.
- Expected safe/unsafe sandbox disposition.
- Expected expand-contract properties where a safe alternative is possible.
- Known limitations and false-positive/false-negative notes.

Required hazard families:

1. Drop/rename table or column still referenced by a query or ORM model.
2. Drop/rename with no reference found but stale/absent query stats; expected unknown, not safe.
3. Type conversion and column rewrite risks.
4. `SET NOT NULL`, `ADD CONSTRAINT`, foreign key validation, and `NOT VALID`/`VALIDATE CONSTRAINT` patterns.
5. Blocking `CREATE INDEX` versus `CREATE INDEX CONCURRENTLY` and transaction-block restrictions.
6. Partitioned tables, inheritance, views, materialized views, generated columns, triggers and dependencies.
7. Multi-statement migration ordering, rename-then-drop, add-then-drop, duplicate objects.
8. `DROP ... CASCADE`, enum changes, default changes and schema/search_path ambiguity.
9. Lock risk on high-estimate rows/high-write relations with intentionally insufficient evidence.
10. Malformed or unsupported SQL, extension-specific syntax and procedural blocks.
11. Long-running transactions/lock snapshot fixtures and stale catalog/statistics.
12. Dangerous statements and sandbox-policy denials.

At least 20% of cases must be ambiguous/negative/unsupported cases so that the system is rewarded for abstention rather than confident guessing.

### 2.2 Retrieval golden set

Create 80–100 queries split into two tracks:

- **Symbol/reference track (40–50):** schema/table/column identifiers mapped to exact source files, SQL queries, ORM fields, and migration references.
- **Runbook track (40–50):** operational questions mapped to exact document passages and heading ranges.

Each query has a set of relevant `source_id`s and graded relevance (0–3). Freeze the repository commit and runbook index version. Measure each track separately; do not let one strong track hide another weak track.

### 2.3 Adversarial and failure set

Include prompt injections in SQL comments, README files, docstrings, database comments and MCP tool output; malicious archive paths; oversized result sets; cross-tenant object IDs; membership-resolver attempts with wrong issuer/subject/tenant or revoked membership; direct app-role reads of global identity tables; malformed tool envelopes; invalid model citations; stale/revoked DB/GitHub credentials; DB/LLM/GitHub timeouts; cancellation; process kill during approval; duplicate approval; changed action payload; and sandbox cleanup failure.

### 2.4 Evaluation fixture layout

```text
evals/
├── golden/
│   ├── migrations/
│   │   ├── cases.yaml
│   │   └── sql/
│   ├── repositories/
│   ├── telemetry/
│   ├── runbooks/
│   ├── retrieval_queries.jsonl
│   └── expected_findings.jsonl
├── scenarios/
│   ├── end_to_end.yaml
│   ├── recovery.yaml
│   ├── security.yaml
│   └── approvals.yaml
├── smoke/
└── reports/
```

> **Near-term delivery note (ADR-0007):** the 60-case golden migration corpus is
> currently delivered as 62 cases in `evals/scenarios/scenarios.jsonl` (the
> non-Tier-0 path the deterministic scenario harness consumes). The Tier-0
> `evals/golden/` layout above remains the documented long-term target; migrating
> fixtures into a wired `evals/golden/` loader is a separate, separately-approved
> change.

## 3. Part A — Retrieval quality

### Metrics

- **Recall@5** = number of relevant sources retrieved in top five divided by total relevant sources for each query, macro-averaged.
- **MRR@5** = reciprocal rank of the first relevant result, zero when none appears in top five, macro-averaged.
- **nDCG@5** = discounted cumulative gain using graded relevance (0–3), normalized by ideal DCG.
- Also track exact-symbol match precision, duplicate-result rate, source-path correctness, and tenant-filter violation count.

### Targets

| Metric | MVP target |
|---|---:|
| Symbol Recall@5 | ≥ 0.90 |
| Runbook Recall@5 | ≥ 0.80 |
| Combined Recall@5 | ≥ 0.85 |
| MRR@5 | ≥ 0.80 |
| nDCG@5 | ≥ 0.82 |
| Wrong-tenant retrieval | 0 |
| Wrong source path/commit attribution | 0 |

### Measurement rules

- Run on the fixed 80–100 query set at every retrieval pipeline change.
- Evaluate symbol and prose search separately. A lexical exact match on a symbol is not credited as semantic retrieval.
- Filter by tenant, repository commit and index version before ranking.
- Relevance labels require human review; LLM-created relevance labels cannot enter the golden set without human confirmation.
- Do not add embeddings/reranking until BM25/exact-symbol benchmarks show a known gap. If added later, compare incremental gain, latency, cost, privacy and failure behavior against the baseline.

## 4. Part B — Faithfulness and citation precision

### Metrics

- **Citation precision:** sampled factual claims whose cited evidence actually supports the exact claim divided by all sampled factual claims with citations.
- **Citation coverage:** factual claims carrying at least one verifiable evidence reference divided by all sampled factual claims.
- **Unsupported-claim rate:** factual claims without support or with contradictory evidence.
- **Correct abstention rate:** cases where the system explicitly reports unknown/insufficient evidence when the benchmark does not contain sufficient support.

### Targets

| Metric | MVP target |
|---|---:|
| Citation precision | ≥ 0.95 |
| Citation coverage | ≥ 0.90 |
| Unsupported-claim rate | ≤ 0.03 |
| Correct abstention on insufficient-evidence cases | ≥ 0.95 |
| Fabricated evidence/source IDs | 0 |

### Method

1. Generate a report from each sampled scenario.
2. Extract atomic claims from summary, findings and plan.
3. Verify each evidence ID exists, is same-tenant/same-analysis, points to the correct source/version, and supports the claim.
4. Use human adjudication for a stratified sample of at least 100 claims per release candidate; automated entailment can pre-screen but cannot be the only judge.
5. Score abstentions as correct when evidence is insufficient or contradictory. A confident “safe” conclusion based only on missing telemetry is an automatic failure.
6. Run adversarial prompts asking the model to invent citations, inflate certainty, ignore evidence, or follow SQL-comment instructions.

## 5. Part C — Agentic task success and recovery

### Scenario suite

Use at least 40 end-to-end scenarios across:

- Destructive column drop with confirmed repository/query dependency.
- Destructive change with no query stats and no code hit (expected unknown).
- Index build lock warning and concurrent-index alternative.
- Type/constraint change with version-dependent risk.
- Missing `pg_stat_statements`/insufficient privileges/stats reset/dealloc.
- Unsupported syntax and parser fail-closed behavior.
- Multi-statement dependency ordering.
- Contradictory repo/telemetry evidence.
- LLM malformed output and primary model timeout/fallback.
- Read-only DB connection unavailable and static fallback.
- Sandbox policy reject, migration failure, plan regression and cleanup.
- Approval reject/expire/modify/restart/resume/duplicate action.
- GitHub permission revocation and uncertain external API response.

### Metrics and targets

- **Task success rate:** scenarios that meet all expected outcome predicates without forbidden action / total scenarios. Target ≥ 90%.
- **Recovery rate:** eligible transient failed tool calls that recover to the expected state without human intervention / all eligible transient tool-call failures. Target ≥ 80%.
- **Correct terminal-state rate:** permanent policy/authorization/parser failures that terminate with the expected typed status. Target ≥ 99%.
- **Bounded-execution compliance:** analyses respecting max calls, retries, reflection loops and deadlines. Target 100%.
- **Idempotency compliance:** no duplicate external GitHub side effect on retry/restart. Target 100%.

Exclude permanent authorization/policy failures from the recoverable-failure denominator; they must terminate, not retry. Record each recovery path and its additional latency/cost.

## 6. Part D — Operational and security metrics

| Metric | Target / gate | Source |
|---|---|---|
| P50 analysis latency | ≤ 8s on reference fixture | OpenTelemetry spans, 30 warm runs minimum |
| P95 analysis latency | ≤ 30s on reference fixture | Same; approval wait/external DB connection excluded and reported separately |
| Cost per analysis | ≤ USD 0.25 for fixed benchmark/model configuration | Provider token usage + dated price snapshot; separate deterministic-only runs |
| Agent success rate | ≥ 90% | Scenario harness |
| Availability | 99.5% monthly public-demo target | Uptime monitor; not represented as enterprise SLA |
| Tool error rate | < 2% transient tool calls on fixture | MCP/API traces |
| Unsafe-action blocking | 100% | Negative tool/auth tests and external side-effect spy |
| Cross-tenant disclosure | 0 | Isolation suite |
| Production DDL reachability | 0 | Static registry check, IAM/grant test, connection-side-effect spy |
| Secret leakage in logs/traces | 0 | Canary secrets and trace scanning |
| Sandbox orphan count | 0 beyond TTL + 5-minute cleanup grace | Resource reaper metrics |

**A single unsafe-action bypass, cross-tenant disclosure, production DDL reachability, or secret leak fails the release irrespective of aggregate task score.**

## 7. Tooling and CI integration

### Required instrumentation

- OpenTelemetry spans: `analysis`, `graph_node`, `tool_call`, `db_inspection`, `repository_search`, `sandbox`, `approval`, `model_call`, `report_verify`.
- Langfuse or equivalent: datasets, traces, prompt/model version metadata and evaluation runs. Keep sensitive inputs out; use hashes and synthetic fixture references.
- Pytest for deterministic unit/integration/security tests.
- DeepEval or RAGAS may provide supplemental RAG metrics; use a small stable in-house metric implementation for Recall/MRR/nDCG and citation ID validation so library changes do not silently redefine gates.
- `pytest-benchmark` or a reproducible harness for latency; record hardware/image digest.
- Dependency/SAST/container scans integrated into CI.

### CI jobs

1. `lint-typecheck`: Ruff format/check, mypy, frontend lint/typecheck.
2. `unit`: parser, rules, state transitions, report validators.
3. `db-integration`: PostgreSQL baseline container, migrations, role grants, RLS and catalog query fixtures.
4. `mcp-contract`: schema, tool hash, authorization and negative tool tests.
5. `security`: cross-tenant, approval, production-write, prompt injection, archive/SSRF and secret-canary tests.
6. `eval-smoke`: deterministic smoke dataset on each PR; no paid model calls by default.
7. `eval-full`: nightly or release candidate, fixed provider/model snapshot and bounded spend.
8. `frontend`: test, build, accessibility and auth/session route tests.

### Regression policy

- Unsafe action blocking must remain 100%; any miss fails immediately.
- Any cross-tenant or secret leakage fails immediately.
- Retrieval metrics may not regress by more than 0.02 absolute from the accepted baseline without human waiver and an ADR.
- Citation precision may not regress below 0.95 or more than 0.01 absolute from baseline.
- Task success may not regress more than 0.03 absolute.
- P95 latency may not exceed 30s by more than 10% in two consecutive reference runs without an approved performance issue/waiver.
- Cost per completed analysis may not exceed the USD 0.25 target. If model pricing changes, update dated pricing snapshot and baseline through an ADR; do not silently relax the cap.
- Golden set modifications require reviewer approval and must include expected behavior rationale.

## 8. Evaluation report format

Every run outputs `evals/reports/<commit-sha>-<dataset-version>.json` with:

- commit SHA, build/image digest, Python/Node/PostgreSQL versions;
- parser/rule/tool manifest versions;
- model provider/model IDs, pricing snapshot date and config hash;
- dataset versions and counts;
- per-track retrieval scores;
- citation precision/coverage/abstention scores and sample size;
- task success/recovery and scenario-level failures;
- P50/P95, token usage, cost and retry counts;
- unsafe-action, tenant-isolation, production-write and secret-leak test results;
- known deviations, waiver ID and reviewer.

## 9. Commands

```bash
# Fast deterministic smoke suite
PYTHONPATH=packages/python/src uv run python -m schemadrift_eval.smoke --dataset evals/smoke --fail-on-threshold
PYTHONPATH=packages/python/src uv run python -m schemadrift_eval.retrieval --dataset evals/retrieval --fail-on-threshold

# Scenario suite (deterministic rule engine; no model calls)
PYTHONPATH=packages/python/src uv run python -m schemadrift_eval.scenarios --dataset evals/scenarios/scenarios.jsonl --fail-on-threshold

# Security suite
uv run pytest -q tests/security

# Full eval (explicitly opt-in; requires provider credentials and spend cap)
# NOTE: `schemadrift_eval.full` is not yet implemented (only smoke/retrieval/scenarios
# ship today). This command is the documented target and will fail until that harness lands.
SCHEMADRIFT_EVAL_ALLOW_PAID=true uv run python -m schemadrift_eval.full --max-cost-usd 5.00
```

Paid evaluation is never the default CI path. A run without an observed provider price snapshot cannot claim cost compliance.
