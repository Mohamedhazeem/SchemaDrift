from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

_PATTERN_ONLY = "pattern_matching"
_ALLOWED_PRIMARY = frozenset({"ast_parser", "mixed"})


class ParseProvenance(StrEnum):
    AST_PARSER = "ast_parser"
    PATTERN_MATCHING = _PATTERN_ONLY
    MIXED = "mixed"


class ParseStatus(StrEnum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    UNSUPPORTED = "unsupported"
    INVALID = "invalid"


class SafetyClaim(StrEnum):
    SAFE = "safe"
    NOT_SAFE = "not_safe"
    UNKNOWN = "unknown"


class PatternMatchingGuardError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ParseResult:
    provenance: ParseProvenance
    status: ParseStatus
    safety_claim: SafetyClaim = SafetyClaim.UNKNOWN

    @property
    def pattern_only(self) -> bool:
        return self.provenance is ParseProvenance.PATTERN_MATCHING


@dataclass(frozen=True, slots=True)
class GuardDecision:
    primary_parser_ok: bool
    safe_established: bool
    flagged: bool
    status: ParseStatus
    reason_code: str


def guard_parse_result(result: ParseResult) -> GuardDecision:
    if result.pattern_only:
        if result.safety_claim is SafetyClaim.SAFE:
            raise PatternMatchingGuardError("pattern matching cannot establish a safe result")
        return GuardDecision(
            primary_parser_ok=False,
            safe_established=False,
            flagged=True,
            status=result.status,
            reason_code="PATTERN_MATCHING_NOT_PRIMARY",
        )

    if result.provenance.value not in _ALLOWED_PRIMARY:
        raise PatternMatchingGuardError(f"unknown provenance: {result.provenance!r}")

    safe_established = (
        result.status is ParseStatus.COMPLETE and result.safety_claim is SafetyClaim.SAFE
    )
    return GuardDecision(
        primary_parser_ok=True,
        safe_established=safe_established,
        flagged=False,
        status=result.status,
        reason_code="PRIMARY_PARSER_OK",
    )


def assert_primary_parser(result: ParseResult) -> None:
    if result.pattern_only:
        raise PatternMatchingGuardError(
            "result derived only from pattern matching may not be the primary parser"
        )


__all__ = [
    "GuardDecision",
    "ParseProvenance",
    "ParseResult",
    "ParseStatus",
    "PatternMatchingGuardError",
    "SafetyClaim",
    "assert_primary_parser",
    "guard_parse_result",
]
