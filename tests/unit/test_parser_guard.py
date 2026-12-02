from __future__ import annotations

import pytest

from schemadrift_core.analysis.parser.guard import (
    GuardDecision,
    ParseProvenance,
    ParseResult,
    ParseStatus,
    PatternMatchingGuardError,
    SafetyClaim,
    assert_primary_parser,
    guard_parse_result,
)


class _UnknownProvenance:
    value = "regex_fallback"


def test_pattern_only_safe_raises() -> None:
    result = ParseResult(
        provenance=ParseProvenance.PATTERN_MATCHING,
        status=ParseStatus.COMPLETE,
        safety_claim=SafetyClaim.SAFE,
    )
    with pytest.raises(PatternMatchingGuardError):
        guard_parse_result(result)


@pytest.mark.parametrize("claim", [SafetyClaim.NOT_SAFE, SafetyClaim.UNKNOWN])
def test_pattern_only_non_safe_is_flagged(claim: SafetyClaim) -> None:
    result = ParseResult(
        provenance=ParseProvenance.PATTERN_MATCHING,
        status=ParseStatus.COMPLETE,
        safety_claim=claim,
    )
    decision = guard_parse_result(result)
    assert isinstance(decision, GuardDecision)
    assert decision.primary_parser_ok is False
    assert decision.safe_established is False
    assert decision.flagged is True
    assert decision.reason_code == "PATTERN_MATCHING_NOT_PRIMARY"
    assert decision.status is ParseStatus.COMPLETE


@pytest.mark.parametrize("provenance", [ParseProvenance.AST_PARSER, ParseProvenance.MIXED])
def test_primary_complete_safe_establishes_safe(provenance: ParseProvenance) -> None:
    result = ParseResult(
        provenance=provenance,
        status=ParseStatus.COMPLETE,
        safety_claim=SafetyClaim.SAFE,
    )
    decision = guard_parse_result(result)
    assert decision.primary_parser_ok is True
    assert decision.safe_established is True
    assert decision.flagged is False
    assert decision.reason_code == "PRIMARY_PARSER_OK"


@pytest.mark.parametrize(
    "status", [ParseStatus.PARTIAL, ParseStatus.UNSUPPORTED, ParseStatus.INVALID]
)
def test_non_complete_never_establishes_safe(status: ParseStatus) -> None:
    result = ParseResult(
        provenance=ParseProvenance.AST_PARSER,
        status=status,
        safety_claim=SafetyClaim.SAFE,
    )
    decision = guard_parse_result(result)
    assert decision.primary_parser_ok is True
    assert decision.safe_established is False
    assert decision.flagged is False


def test_unknown_provenance_raises() -> None:
    result = ParseResult(
        provenance=_UnknownProvenance(),
        status=ParseStatus.COMPLETE,
        safety_claim=SafetyClaim.SAFE,
    )
    with pytest.raises(PatternMatchingGuardError):
        guard_parse_result(result)


def test_assert_primary_parser_rejects_pattern_only() -> None:
    result = ParseResult(
        provenance=ParseProvenance.PATTERN_MATCHING,
        status=ParseStatus.COMPLETE,
        safety_claim=SafetyClaim.UNKNOWN,
    )
    with pytest.raises(PatternMatchingGuardError):
        assert_primary_parser(result)


def test_assert_primary_parser_accepts_ast() -> None:
    result = ParseResult(
        provenance=ParseProvenance.AST_PARSER,
        status=ParseStatus.COMPLETE,
        safety_claim=SafetyClaim.SAFE,
    )
    assert assert_primary_parser(result) is None
