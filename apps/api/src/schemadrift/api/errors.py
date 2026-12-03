from enum import StrEnum
from typing import Any

from fastapi import HTTPException


class ErrorCode(StrEnum):
    VALIDATION_ERROR = "VALIDATION_ERROR"
    UNSUPPORTED_SYNTAX = "UNSUPPORTED_SYNTAX"
    AUTHORIZATION_DENIED = "AUTHORIZATION_DENIED"
    NOT_FOUND = "NOT_FOUND"
    RATE_LIMITED = "RATE_LIMITED"
    UPSTREAM_TIMEOUT = "UPSTREAM_TIMEOUT"
    INTERNAL = "INTERNAL"


_STATUS_BY_CODE: dict[ErrorCode, int] = {
    ErrorCode.VALIDATION_ERROR: 422,
    ErrorCode.UNSUPPORTED_SYNTAX: 422,
    ErrorCode.AUTHORIZATION_DENIED: 403,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.RATE_LIMITED: 429,
    ErrorCode.UPSTREAM_TIMEOUT: 504,
    ErrorCode.INTERNAL: 500,
}

_SAFE_MESSAGE: dict[ErrorCode, str] = {
    ErrorCode.VALIDATION_ERROR: "Request could not be validated",
    ErrorCode.UNSUPPORTED_SYNTAX: "Migration contains unsupported syntax",
    ErrorCode.AUTHORIZATION_DENIED: "Request is not permitted",
    ErrorCode.NOT_FOUND: "Resource not found",
    ErrorCode.RATE_LIMITED: "Too many requests",
    ErrorCode.UPSTREAM_TIMEOUT: "Upstream service timed out",
    ErrorCode.INTERNAL: "Internal error",
}

_NON_ENUMERATING_CODES = frozenset({ErrorCode.NOT_FOUND, ErrorCode.AUTHORIZATION_DENIED})


def _body(code: ErrorCode, message: str, details: Any | None) -> dict[str, Any]:
    body: dict[str, Any] = {"code": code.value, "message": message}
    if details is not None:
        body["details"] = details
    return body


def error(
    code: ErrorCode, *, message: str | None = None, details: Any | None = None
) -> HTTPException:
    if code in _NON_ENUMERATING_CODES and message is not None:
        raise ValueError("non-enumerating codes must use the shared generic message")
    safe = message if message is not None else _SAFE_MESSAGE[code]
    return HTTPException(status_code=_STATUS_BY_CODE[code], detail=_body(code, safe, details))


def not_found(*, details: Any | None = None) -> HTTPException:
    return error(ErrorCode.NOT_FOUND, details=details)


def cross_tenant(*, details: Any | None = None) -> HTTPException:
    return not_found(details=details)


def authorization_denied(*, details: Any | None = None) -> HTTPException:
    return error(ErrorCode.AUTHORIZATION_DENIED, details=details)


__all__ = [
    "ErrorCode",
    "authorization_denied",
    "cross_tenant",
    "error",
    "not_found",
]
