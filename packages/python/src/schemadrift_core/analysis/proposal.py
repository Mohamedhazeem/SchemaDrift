from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from schemadrift_core.analysis.rules.graph import DependencyGraph
from schemadrift_core.domain.finding import Finding, FindingStatus, Reversibility

_INDICATIVE_NOTE = (
    "Environment differences invalidate a direct comparison; results are "
    "indicative only and are not a production performance benchmark."
)
_COMPARABLE_NOTE = (
    "Plans share the same PostgreSQL version, settings, and fixture; comparison "
    "is valid for this environment only and is not a production performance "
    "benchmark."
)


@dataclass(frozen=True, slots=True)
class PlanEnvironment:
    postgres_version: str
    settings: frozenset[tuple[str, str]]
    fixture_id: str


@dataclass(frozen=True, slots=True)
class PlanComparison:
    comparable: bool
    differences: tuple[str, ...]
    note: str


def _environment_differences(env_a: PlanEnvironment, env_b: PlanEnvironment) -> tuple[str, ...]:
    differences: list[str] = []
    if env_a.postgres_version != env_b.postgres_version:
        differences.append(
            f"postgres_version mismatch: {env_a.postgres_version!r} != {env_b.postgres_version!r}"
        )
    if env_a.settings != env_b.settings:
        only_a = sorted(env_a.settings - env_b.settings)
        only_b = sorted(env_b.settings - env_a.settings)
        differences.append(f"settings mismatch: only_in_a={only_a!r} only_in_b={only_b!r}")
    if env_a.fixture_id != env_b.fixture_id:
        differences.append(f"fixture_id mismatch: {env_a.fixture_id!r} != {env_b.fixture_id!r}")
    return tuple(differences)


def compare_plans(
    env_a: PlanEnvironment,
    plan_a: object,
    env_b: PlanEnvironment,
    plan_b: object,
) -> PlanComparison:
    differences = _environment_differences(env_a, env_b)
    comparable = not differences
    note = _COMPARABLE_NOTE if comparable else _INDICATIVE_NOTE
    return PlanComparison(comparable=comparable, differences=differences, note=note)


class RecoveryMode(StrEnum):
    BACKUP_RESTORE = "backup_restore"
    FORWARD_FIX = "forward_fix"
    REVERSIBLE = "reversible"


@dataclass(frozen=True, slots=True)
class ProposalStage:
    order: int
    name: str
    description: str
    compatibility: tuple[str, ...]
    validation: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class MigrationProposal:
    stages: tuple[ProposalStage, ...]
    compatibility_window: str
    dual_read_write: tuple[str, ...]
    backfill: tuple[str, ...]
    cleanup: tuple[str, ...]
    risks: tuple[str, ...]
    recovery: RecoveryMode
    rollback_note: str


_STAGE_TEMPLATES: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "expand",
        "Apply additive, backward-compatible changes only; remove or rewrite nothing yet.",
        ("old and new application versions both work against the expanded schema",),
        ("confirm the expanded schema applies cleanly on a disposable sandbox",),
    ),
    (
        "dual-write",
        "Application writes to both the old and the new structure during the transition.",
        ("both the old and the new code paths remain valid",),
        ("verify writes land in both structures with no data loss",),
    ),
    (
        "backfill",
        "Populate the new structure in bounded, throttled batches.",
        ("backfill runs without blocking reads or taking long locks",),
        ("reconcile row counts and checksums before proceeding",),
    ),
    (
        "validate",
        "Confirm correctness and plan quality before removing the old structure.",
        ("the new structure is fully populated and consistent",),
        ("run read and write correctness checks and a plain plan comparison",),
    ),
    (
        "contract",
        "Remove the old structure only after validation has passed.",
        ("no remaining reader depends on the old structure",),
        ("confirm zero references remain in the pinned snapshot",),
    ),
    (
        "cleanup",
        "Remove temporary dual-write code and obsolete transition objects.",
        ("the transition is complete and stable",),
        ("verify the final schema matches the intended target",),
    ),
)

_DUAL_READ_WRITE: tuple[str, ...] = (
    "read the new structure with a fallback to the old one until backfill completes",
    "write to both the old and the new structure during the transition",
    "compare old and new reads to detect divergence before the contract stage",
)

_BACKFILL: tuple[str, ...] = (
    "run backfill in bounded batches after dual-write is live",
    "throttle batches to avoid long locks and replication lag",
    "verify counts and checksums before the contract stage",
)

_CLEANUP: tuple[str, ...] = (
    "remove dual-write paths once backfill and validation are verified",
    "retire the old structure only after the contract stage passes",
    "remove temporary jobs and objects created for the transition",
)

_RECOVERY_RANK: dict[Reversibility, int] = {
    Reversibility.REVERSIBLE: 0,
    Reversibility.FORWARD_FIX_ONLY: 1,
    Reversibility.BACKUP_RESTORE_REQUIRED: 2,
    Reversibility.UNKNOWN: 3,
}

_RECOVERY_BY_RANK: tuple[RecoveryMode, ...] = (
    RecoveryMode.REVERSIBLE,
    RecoveryMode.FORWARD_FIX,
    RecoveryMode.BACKUP_RESTORE,
    RecoveryMode.BACKUP_RESTORE,
)

_DESTRUCTIVE: frozenset[Reversibility] = frozenset(
    {Reversibility.FORWARD_FIX_ONLY, Reversibility.BACKUP_RESTORE_REQUIRED}
)

_ROLLBACK_NOTES: dict[RecoveryMode, str] = {
    RecoveryMode.REVERSIBLE: (
        "Recovery is a manual, reviewed action. This change is reversible by design, so an "
        "inverse step may be prepared, but nothing runs automatically and no rollback is "
        "fabricated."
    ),
    RecoveryMode.FORWARD_FIX: (
        "Recovery is a manual, reviewed action. This change can only be corrected by a forward "
        "fix, so no inverse step is fabricated and nothing runs automatically."
    ),
    RecoveryMode.BACKUP_RESTORE: (
        "Recovery is a manual, reviewed action. This change requires restoring a verified backup "
        "taken before the change, so no inverse step is fabricated and nothing runs "
        "automatically."
    ),
}


def _dedupe(items: list[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        result.append(item)
    return tuple(result)


def _build_stages() -> tuple[ProposalStage, ...]:
    return tuple(
        ProposalStage(
            order=index,
            name=name,
            description=description,
            compatibility=compatibility,
            validation=validation,
        )
        for index, (name, description, compatibility, validation) in enumerate(
            _STAGE_TEMPLATES, start=1
        )
    )


def _compatibility_window(target_major: int) -> str:
    return (
        "Old and new application versions must both run against the expanded schema from the "
        f"expand stage until the contract stage completes on PostgreSQL {target_major} and newer."
    )


def _recovery_from_findings(findings: Sequence[Finding]) -> RecoveryMode:
    if not findings:
        return RecoveryMode.REVERSIBLE
    rank = max(_RECOVERY_RANK[finding.reversibility] for finding in findings)
    return _RECOVERY_BY_RANK[rank]


def _build_risks(findings: Sequence[Finding], graph: DependencyGraph) -> tuple[str, ...]:
    risks: list[str] = []
    if graph.has_cycle():
        risks.append("dependency graph contains a cycle; stage ordering may be incomplete")
    for finding in findings:
        if finding.status is FindingStatus.UNKNOWN and finding.reversibility in _DESTRUCTIVE:
            risks.append(
                f"UNKNOWN risk: {finding.title} has no supporting evidence and is not treated "
                "as a safe step"
            )
        elif finding.reversibility is Reversibility.BACKUP_RESTORE_REQUIRED:
            risks.append(f"recovery requires a verified backup: {finding.title}")
        elif finding.reversibility is Reversibility.FORWARD_FIX_ONLY:
            risks.append(f"forward fix only, no inverse step: {finding.title}")
    return _dedupe(risks)


def generate_proposal(
    findings: Sequence[Finding],
    graph: DependencyGraph,
    *,
    target_major: int,
) -> MigrationProposal:
    ordered = sorted(
        findings,
        key=lambda finding: (
            finding.rule_id,
            finding.title,
            finding.reversibility.value,
            finding.status.value,
        ),
    )
    recovery = _recovery_from_findings(ordered)
    return MigrationProposal(
        stages=_build_stages(),
        compatibility_window=_compatibility_window(target_major),
        dual_read_write=_DUAL_READ_WRITE,
        backfill=_BACKFILL,
        cleanup=_CLEANUP,
        risks=_build_risks(ordered, graph),
        recovery=recovery,
        rollback_note=_ROLLBACK_NOTES[recovery],
    )


__all__ = [
    "MigrationProposal",
    "PlanComparison",
    "PlanEnvironment",
    "ProposalStage",
    "RecoveryMode",
    "compare_plans",
    "generate_proposal",
]
