from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

_MODELED_MAJORS = (15, 16, 17, 18)
_TRANSACTION_BLOCK = "transaction_block"
_READS = "reads"
_WRITES = "writes"


class LockMode(StrEnum):
    ACCESS_SHARE = "access_share"
    ROW_SHARE = "row_share"
    ROW_EXCLUSIVE = "row_exclusive"
    SHARE_UPDATE_EXCLUSIVE = "share_update_exclusive"
    SHARE = "share"
    SHARE_ROW_EXCLUSIVE = "share_row_exclusive"
    EXCLUSIVE = "exclusive"
    ACCESS_EXCLUSIVE = "access_exclusive"


class LockImpact(StrEnum):
    NONE = "none"
    BLOCKS_READS = "blocks_reads"
    BLOCKS_WRITES = "blocks_writes"
    BLOCKS_ALL = "blocks_all"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class LockAssessment:
    mode: LockMode | None
    impact: LockImpact
    blocks: tuple[str, ...]
    versioned: bool
    reason_code: str


_VERIFIED = "MATRIX_VERIFIED"
_UNMODED = "UNMODED_VARIANT"

_BASE_MATRIX: dict[str, LockAssessment] = {
    "DROP COLUMN": LockAssessment(
        mode=LockMode.ACCESS_EXCLUSIVE,
        impact=LockImpact.BLOCKS_ALL,
        blocks=(_READS, _WRITES),
        versioned=True,
        reason_code=_VERIFIED,
    ),
    "CREATE INDEX": LockAssessment(
        mode=LockMode.SHARE,
        impact=LockImpact.BLOCKS_WRITES,
        blocks=(_WRITES,),
        versioned=True,
        reason_code=_VERIFIED,
    ),
    "SET NOT NULL": LockAssessment(
        mode=LockMode.ACCESS_EXCLUSIVE,
        impact=LockImpact.BLOCKS_ALL,
        blocks=(_READS, _WRITES),
        versioned=True,
        reason_code=_VERIFIED,
    ),
    "ADD FK": LockAssessment(
        mode=LockMode.SHARE_ROW_EXCLUSIVE,
        impact=LockImpact.BLOCKS_WRITES,
        blocks=(_WRITES,),
        versioned=True,
        reason_code=_VERIFIED,
    ),
}

_CONCURRENT_INDEX = LockAssessment(
    mode=LockMode.SHARE_UPDATE_EXCLUSIVE,
    impact=LockImpact.NONE,
    blocks=(_TRANSACTION_BLOCK,),
    versioned=True,
    reason_code=_VERIFIED,
)

_LOCK_MATRIX: dict[tuple[str, int, bool], LockAssessment] = {
    (kind, major, False): assessment
    for major in _MODELED_MAJORS
    for kind, assessment in _BASE_MATRIX.items()
}
for _major in _MODELED_MAJORS:
    _LOCK_MATRIX[("CREATE INDEX", _major, True)] = _CONCURRENT_INDEX

_UNKNOWN_ASSESSMENT = LockAssessment(
    mode=None,
    impact=LockImpact.UNKNOWN,
    blocks=(),
    versioned=False,
    reason_code=_UNMODED,
)


def _normalize_kind(kind: str) -> str:
    return " ".join(kind.split()).upper()


def assess_lock(kind: str, *, target_major: int, concurrently: bool = False) -> LockAssessment:
    normalized = _normalize_kind(kind)
    assessment = _LOCK_MATRIX.get((normalized, target_major, concurrently))
    if assessment is None:
        return _UNKNOWN_ASSESSMENT
    return assessment


__all__ = [
    "LockAssessment",
    "LockImpact",
    "LockMode",
    "assess_lock",
]
