from __future__ import annotations

from dataclasses import fields

from schemadrift_core.analysis.rules.lock_matrix import (
    LockAssessment,
    LockImpact,
    LockMode,
    assess_lock,
)


def test_verified_drop_column_blocks_all() -> None:
    result = assess_lock("DROP COLUMN", target_major=18)
    assert isinstance(result, LockAssessment)
    assert result.mode is LockMode.ACCESS_EXCLUSIVE
    assert result.impact is LockImpact.BLOCKS_ALL
    assert result.versioned is True
    assert result.reason_code == "MATRIX_VERIFIED"
    assert set(result.blocks) == {"reads", "writes"}


def test_verified_create_index_blocks_writes() -> None:
    result = assess_lock("CREATE INDEX", target_major=17)
    assert result.mode is LockMode.SHARE
    assert result.impact is LockImpact.BLOCKS_WRITES
    assert result.versioned is True
    assert result.reason_code == "MATRIX_VERIFIED"
    assert set(result.blocks) == {"writes"}


def test_verified_create_index_concurrently_is_distinct() -> None:
    result = assess_lock("CREATE INDEX", target_major=18, concurrently=True)
    assert result.mode is LockMode.SHARE_UPDATE_EXCLUSIVE
    assert result.impact is LockImpact.NONE
    assert result.versioned is True
    assert result.reason_code == "MATRIX_VERIFIED"
    assert "transaction_block" in result.blocks


def test_verified_set_not_null_blocks_all() -> None:
    result = assess_lock("SET NOT NULL", target_major=16)
    assert result.mode is LockMode.ACCESS_EXCLUSIVE
    assert result.impact is LockImpact.BLOCKS_ALL
    assert result.versioned is True
    assert result.reason_code == "MATRIX_VERIFIED"


def test_verified_add_fk_blocks_writes() -> None:
    result = assess_lock("ADD FK", target_major=15)
    assert result.mode is LockMode.SHARE_ROW_EXCLUSIVE
    assert result.impact is LockImpact.BLOCKS_WRITES
    assert result.versioned is True
    assert result.reason_code == "MATRIX_VERIFIED"
    assert set(result.blocks) == {"writes"}


def test_unmodeled_kind_is_unknown() -> None:
    result = assess_lock("TRUNCATE TABLE", target_major=18)
    assert result.mode is None
    assert result.impact is LockImpact.UNKNOWN
    assert result.versioned is False
    assert result.reason_code == "UNMODED_VARIANT"
    assert result.blocks == ()


def test_unsupported_major_is_unknown() -> None:
    for major in (14, 19, 12):
        result = assess_lock("DROP COLUMN", target_major=major)
        assert result.impact is LockImpact.UNKNOWN
        assert result.versioned is False
        assert result.reason_code == "UNMODED_VARIANT"


def test_concurrently_variant_not_modeled_for_non_index() -> None:
    result = assess_lock("DROP COLUMN", target_major=18, concurrently=True)
    assert result.impact is LockImpact.UNKNOWN
    assert result.versioned is False
    assert result.reason_code == "UNMODED_VARIANT"


def test_concurrently_distinct_from_non_concurrently() -> None:
    plain = assess_lock("CREATE INDEX", target_major=18, concurrently=False)
    concurrent = assess_lock("CREATE INDEX", target_major=18, concurrently=True)
    assert plain.mode is not concurrent.mode
    assert plain.impact is not concurrent.impact
    assert plain.blocks != concurrent.blocks


def test_all_supported_majors_modeled() -> None:
    for major in (15, 16, 17, 18):
        result = assess_lock("DROP COLUMN", target_major=major)
        assert result.versioned is True
        assert result.reason_code == "MATRIX_VERIFIED"


def test_kind_normalization_is_case_and_space_insensitive() -> None:
    result = assess_lock("  create   index  ", target_major=18)
    assert result.versioned is True
    assert result.mode is LockMode.SHARE


def test_assessment_has_no_duration_attribute() -> None:
    field_names = {f.name for f in fields(LockAssessment)}
    assert field_names == {"mode", "impact", "blocks", "versioned", "reason_code"}
    result = assess_lock("DROP COLUMN", target_major=18)
    assert not hasattr(result, "duration")
