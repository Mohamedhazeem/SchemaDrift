from __future__ import annotations

import hashlib

import pytest

from schemadrift.application.upload import (
    UploadedMigration,
    UploadErrorCode,
    UploadValidationError,
    validate_upload,
)


def test_valid_utf8_is_accepted() -> None:
    data = b"ALTER TABLE users ADD COLUMN age int;\n"
    result = validate_upload(data, filename="001_init.sql")
    assert isinstance(result, UploadedMigration)
    assert result.content == data
    assert result.size == len(data)
    assert result.sha256 == hashlib.sha256(data).digest()
    assert result.encoding == "utf-8"


def test_oversize_is_rejected() -> None:
    data = b"select 1;"
    with pytest.raises(UploadValidationError) as excinfo:
        validate_upload(data, filename="001.sql", max_bytes=4)
    assert excinfo.value.code is UploadErrorCode.VALIDATION_ERROR


def test_empty_is_rejected() -> None:
    with pytest.raises(UploadValidationError) as excinfo:
        validate_upload(b"", filename="001.sql")
    assert excinfo.value.code is UploadErrorCode.VALIDATION_ERROR


def test_nul_byte_is_rejected() -> None:
    data = b"select 1;\x00select 2;"
    with pytest.raises(UploadValidationError) as excinfo:
        validate_upload(data, filename="001.sql")
    assert excinfo.value.code is UploadErrorCode.VALIDATION_ERROR


def test_invalid_utf8_is_rejected() -> None:
    data = b"select \xff\xfe;"
    with pytest.raises(UploadValidationError) as excinfo:
        validate_upload(data, filename="001.sql")
    assert excinfo.value.code is UploadErrorCode.VALIDATION_ERROR


def test_filename_with_traversal_is_metadata_only() -> None:
    data = b"ALTER TABLE t ADD COLUMN c int;"
    result = validate_upload(data, filename="../../etc/passwd")
    assert result.content == data
    assert result.size == len(data)
    assert result.sha256 == hashlib.sha256(data).digest()


def test_empty_filename_is_rejected() -> None:
    with pytest.raises(UploadValidationError):
        validate_upload(b"select 1;", filename="")


def test_overlong_filename_is_rejected() -> None:
    with pytest.raises(UploadValidationError):
        validate_upload(b"select 1;", filename="a" * 256)


def test_max_length_filename_is_accepted() -> None:
    result = validate_upload(b"select 1;", filename="a" * 255)
    assert result.size == len(b"select 1;")


def test_error_code_is_compatible_with_api_validation_error() -> None:
    assert UploadErrorCode.VALIDATION_ERROR == "VALIDATION_ERROR"
    assert UploadErrorCode.VALIDATION_ERROR.value == "VALIDATION_ERROR"


def test_uploaded_migration_is_immutable() -> None:
    from dataclasses import FrozenInstanceError

    result = validate_upload(b"select 1;", filename="001.sql")
    with pytest.raises(FrozenInstanceError):
        result.size = 1  # type: ignore[misc]


def test_limit_cannot_be_raised_above_default() -> None:
    data = b"x" * 1_048_577
    with pytest.raises(UploadValidationError):
        validate_upload(data, filename="001.sql", max_bytes=10 * 1_048_576)


def test_non_positive_limit_is_rejected() -> None:
    with pytest.raises(UploadValidationError):
        validate_upload(b"select 1;", filename="001.sql", max_bytes=0)
