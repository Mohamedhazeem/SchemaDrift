import json
from typing import Any, cast

import pytest
from fastapi import HTTPException

from schemadrift.api.errors import (
    ErrorCode,
    authorization_denied,
    cross_tenant,
    error,
    not_found,
)

EXPECTED_STATUS = {
    ErrorCode.VALIDATION_ERROR: 422,
    ErrorCode.UNSUPPORTED_SYNTAX: 422,
    ErrorCode.AUTHORIZATION_DENIED: 403,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.RATE_LIMITED: 429,
    ErrorCode.UPSTREAM_TIMEOUT: 504,
    ErrorCode.INTERNAL: 500,
}


def _detail(exc: HTTPException) -> dict[str, Any]:
    return cast(dict[str, Any], exc.detail)


@pytest.mark.parametrize("code", list(ErrorCode))
def test_each_error_code_maps_to_expected_status(code: ErrorCode) -> None:
    result = error(code)
    assert isinstance(result, HTTPException)
    assert result.status_code == EXPECTED_STATUS[code]
    assert _detail(result)["code"] == code.value


def test_cross_tenant_is_byte_identical_to_not_found() -> None:
    left = cross_tenant()
    right = not_found()
    assert left.status_code == right.status_code
    assert json.dumps(left.detail, sort_keys=True) == json.dumps(right.detail, sort_keys=True)


def test_cross_tenant_details_are_byte_identical_to_not_found() -> None:
    details = {"resource": "analysis"}
    left = cross_tenant(details=details)
    right = not_found(details=details)
    assert json.dumps(_detail(left), sort_keys=True) == json.dumps(_detail(right), sort_keys=True)


@pytest.mark.parametrize("code", [ErrorCode.NOT_FOUND, ErrorCode.AUTHORIZATION_DENIED])
def test_non_enumerating_codes_reject_custom_message(code: ErrorCode) -> None:
    with pytest.raises(ValueError):
        error(code, message="custom")


def test_non_enumerating_codes_use_shared_generic_message() -> None:
    assert _detail(not_found())["message"] == "Resource not found"
    assert _detail(authorization_denied())["message"] == "Request is not permitted"


def test_enumerating_code_accepts_custom_message() -> None:
    result = error(ErrorCode.VALIDATION_ERROR, message="custom", details={"field": "x"})
    assert _detail(result) == {
        "code": "VALIDATION_ERROR",
        "message": "custom",
        "details": {"field": "x"},
    }


def test_details_omitted_when_none() -> None:
    assert "details" not in _detail(not_found())
