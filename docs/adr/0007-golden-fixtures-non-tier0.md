# ADR-0007 — Golden migration fixtures delivered via the non-Tier-0 scenario corpus

- **Status:** Accepted
- **Date:** 2026-12-03
- **Decision owners:** Mohamedhazeem (project owner)
- **Related spec/tasks:** spec.md NFR-4, SC-007, FR-042; tasks.md T051 (US4); constitution.md §9 (Tier-0), §10 (change control); docs/evaluation.md §2
- **Supersedes:** None

## Context

Task T051 requires "60 golden migration fixtures + expected findings in
`evals/golden/migrations/`". `evals/golden/` is a Tier-0 protected asset
(constitution.md §9 line 155): even additive new files there require human
approval + an ADR (precedent: ADR-0004).

A converge check found that **no code reads `evals/golden/`** — `grep` for
"golden" across all `*.py` returns zero matches. The only harness that consumes
migration cases *with expected findings* is
`packages/python/src/schemadrift_eval/scenarios.py`, which reads
`evals/scenarios/scenarios.jsonl` (fields `id, sql, target_major, expect_status,
expect_rule_ids, evidence`). `evals/scenarios/` is **not** Tier-0. The shipped
scenario corpus is 14 cases; NFR-4 requires 60–100.

The project owner granted explicit approval on 2026-12-03 to deliver the 60-case
corpus without touching the Tier-0 `evals/golden/` tree, by relocating the
fixtures to the non-Tier-0 scenario corpus and reconciling the task/doc wording.

## Decision

1. Deliver the 60 synthetic migration cases (with expected rule IDs, status, and
   evidence) by expanding `evals/scenarios/scenarios.jsonl` to ≥ 60 cases. This is
   the path the deterministic rule-engine harness actually consumes.
2. Do **not** create files under `evals/golden/`; the Tier-0 tree remains
   untouched (only `.gitkeep`). The `evals/golden/` design in `evaluation.md`
   remains the documented long-term layout; this ADR records the near-term
   delivery path and the divergence.
3. Reconcile wording: T051 in `tasks.md` is annotated to reference the
   non-Tier-0 scenario corpus as the delivered location, with a note that the
   Tier-0 `evals/golden/` migration remains a future, separately-approved change.
4. Fixtures MUST be deterministic, synthetic, and include ≥ 20% ambiguous /
   negative / unsupported cases (evaluation.md §2.1), and MUST NOT weaken any
   existing scenario expectation or threshold.

## Alternatives considered

| Option | Advantages | Disadvantages | Reason |
|---|---|---|---|
| Write 60 files under `evals/golden/migrations/` | Matches doc layout literally | Tier-0 write; still unread by any harness (dead data) | Rejected — needs ADR + remains unwired |
| Add a new loader for `evals/golden/` | Uses doc layout | New code + Tier-0 + larger slice | Deferred — separate approved change |
| Expand `evals/scenarios/scenarios.jsonl` (chosen) | Consumed by harness; non-Tier-0; no new code | Diverges from evaluation.md layout | Accepted — owner approved |

## Consequences

### Positive
- 60 harness-consumed cases with expected findings; NFR-4 scale progress; no Tier-0 write.
- Existing scenario tests (`test_eval_harnesses.py`) gate the new corpus.

### Negative / trade-offs
- `evaluation.md`/`tasks.md` layout wording diverges from the delivered path until
  a future ADR migrates fixtures into a wired `evals/golden/` loader.

### Security and privacy impact
- Tenant isolation: none (synthetic public fixtures).
- Authorization/autonomy tier: none.
- Data egress/retention: none.
- Secrets/credentials: none.
- Threat-model changes: none.

### Reliability and operability
- Failure modes: `scenarios_main --fail-on-threshold` fails CI on any regression.
- Recovery/rollback: revert the `scenarios.jsonl` additions; no data migration.
- Observability/alerts: scenario pass rate printed by the harness.
- Cost/latency: negligible offline eval time.

## Verification

```bash
PYTHONPATH=packages/python/src uv run python -m schemadrift_eval.scenarios --dataset evals/scenarios/scenarios.jsonl --fail-on-threshold
uv run pytest -q tests/unit/test_eval_harnesses.py
```

## Rollback / migration plan

Revert the `evals/scenarios/scenarios.jsonl` additions and this ADR. No schema or
data migration. The Tier-0 `evals/golden/` tree was never modified.

## Approval record

- **Human approver:** Mohamedhazeem (project owner)
- **Approval date:** 2026-12-03
- **Scope of approval:** deliver the 60-case golden migration corpus via the
  non-Tier-0 `evals/scenarios/scenarios.jsonl` path; do not modify `evals/golden/`;
  reconcile task/doc wording.
- **Evidence/PR:** owner approval recorded in the 2026-12-03 converge session; PR link to be attached on commit.