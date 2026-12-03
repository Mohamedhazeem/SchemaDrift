from __future__ import annotations

from schemadrift_core.analysis.rules._shared import RULE_CREATE_INDEX_CONCURRENTLY, _build
from schemadrift_core.analysis.rules.engine import RuleContext
from schemadrift_core.analysis.rules.lock_matrix import assess_lock
from schemadrift_core.domain.finding import (
    Confidence,
    Finding,
    FindingStatus,
    Reversibility,
)


def evaluate_create_index_concurrently(ctx: RuleContext) -> tuple[Finding, ...]:
    findings: list[Finding] = []
    for statement in ctx.statements:
        if statement.kind != "CREATE INDEX CONCURRENTLY":
            continue
        assessment = assess_lock("CREATE INDEX", target_major=ctx.target_major, concurrently=True)
        findings.append(
            _build(
                ctx,
                RULE_CREATE_INDEX_CONCURRENTLY,
                statement,
                title="Concurrent index build cannot run in a transaction block",
                status=FindingStatus.CONFIRMED,
                confidence=Confidence.HIGH,
                summary=(
                    "CREATE INDEX CONCURRENTLY cannot run inside a transaction block. It holds "
                    "SHARE_UPDATE_EXCLUSIVE, which still blocks other concurrent index builds and "
                    "DDL on the table, and it is not free of cost: it performs a full index build "
                    "and can take a long time on large tables, so throttle and monitor it."
                ),
                recommendation={
                    "concurrently": True,
                    "lock": {
                        "mode": assessment.mode.value if assessment.mode else None,
                        "impact": assessment.impact.value,
                        "blocks": list(assessment.blocks),
                        "reason_code": assessment.reason_code,
                    },
                    "caveats": [
                        "not_free_of_locks",
                        "not_free_of_cost",
                        "blocks_other_concurrent_index_builds_and_ddl",
                        "throttle_and_monitor",
                    ],
                },
                reversibility=Reversibility.REVERSIBLE,
                unresolved=(),
            )
        )
    return tuple(findings)
