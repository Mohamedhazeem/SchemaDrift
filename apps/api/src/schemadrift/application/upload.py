"""Migration upload validation (FR-001, FR-002, US1-AS2, T029).

Validates a single submitted migration before any parsing or database access. The
rules are deterministic and pure: enforce a size bound (default 1 MiB, configurable
downward only), reject empty content, reject binary content (NUL byte) and ambiguous
or non-UTF-8 encodings, and validate the filename length without ever treating the
filename as a filesystem path. A content hash is computed with SHA-256 so the upload
can be bound to an immutable analysis record. Failures raise a typed
:class:`UploadValidationError` whose ``code`` is compatible with the API
``ErrorCode.VALIDATION_ERROR`` so no database tool is reached on invalid input.

This module is application-layer: it depends only on the standard library and defines
no framework, database, or vendor imports.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import StrEnum

__all__ = [
    "UploadedMigration",
    "UploadErrorCode",
    "UploadValidationError",
    "validate_upload",
]

_DEFAULT_MAX_BYTES = 1_048_576
_MIN_FILENAME_LENGTH = 1
_MAX_FILENAME_LENGTH = 255
_NUL = 0x00
_UTF8 = "utf-8"


class UploadErrorCode(StrEnum):
    VALIDATION_ERROR = "VALIDATION_ERROR"


class UploadValidationError(Exception):
    """Typed upload rejection carrying an API-compatible error code."""

    def __init__(
        self, message: str, *, code: UploadErrorCode = UploadErrorCode.VALIDATION_ERROR
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code


@dataclass(frozen=True, slots=True)
class UploadedMigration:
    content: bytes
    sha256: bytes
    size: int
    encoding: str


def validate_upload(
    data: bytes, *, filename: str, max_bytes: int = _DEFAULT_MAX_BYTES
) -> UploadedMigration:
    # Downward-only: a caller may tighten the limit but never raise it above 1 MiB.
    effective_max = min(max_bytes, _DEFAULT_MAX_BYTES)
    if effective_max <= 0:
        raise UploadValidationError("migration size limit must be positive")
    if len(data) > effective_max:
        raise UploadValidationError("migration exceeds the maximum allowed size")
    if not data:
        raise UploadValidationError("migration is empty")
    if not _MIN_FILENAME_LENGTH <= len(filename) <= _MAX_FILENAME_LENGTH:
        raise UploadValidationError("filename length must be between 1 and 255 characters")
    if _NUL in data:
        raise UploadValidationError("migration contains a NUL byte and is treated as binary")
    try:
        data.decode(_UTF8)
    except UnicodeDecodeError as exc:
        raise UploadValidationError("migration is not valid UTF-8") from exc
    return UploadedMigration(
        content=data,
        sha256=hashlib.sha256(data).digest(),
        size=len(data),
        encoding=_UTF8,
    )
