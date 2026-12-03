import pytest

from schemadrift.agent.errors import (
    FailureCategory,
    FailureClass,
    classify_failure,
)

TERMINAL_CATEGORIES = [
    FailureCategory.AUTHORIZATION,
    FailureCategory.POLICY,
    FailureCategory.VALIDATION,
    FailureCategory.UNSUPPORTED_SYNTAX,
]

TRANSIENT_CATEGORIES = [
    FailureCategory.TIMEOUT,
    FailureCategory.CONNECTION,
    FailureCategory.TRANSIENT_SERVER,
    FailureCategory.MALFORMED_RESPONSE,
    FailureCategory.INCOMPLETE_PAGINATION,
    FailureCategory.SCHEMA_VALIDATION,
]


@pytest.mark.parametrize("category", TERMINAL_CATEGORIES)
def test_terminal_categories_are_not_retryable(category: FailureCategory) -> None:
    result = classify_failure(category)
    assert isinstance(result, FailureClass)
    assert result.category is category
    assert result.terminal is True
    assert result.retryable is False


@pytest.mark.parametrize("category", TRANSIENT_CATEGORIES)
def test_transient_categories_are_retryable(category: FailureCategory) -> None:
    result = classify_failure(category)
    assert isinstance(result, FailureClass)
    assert result.category is category
    assert result.terminal is False
    assert result.retryable is True


def test_unknown_fails_closed() -> None:
    result = classify_failure(FailureCategory.UNKNOWN)
    assert result.category is FailureCategory.UNKNOWN
    assert result.terminal is True
    assert result.retryable is False


def test_every_category_is_classified_consistently() -> None:
    for category in FailureCategory:
        result = classify_failure(category)
        assert result.category is category
        assert not (result.terminal and result.retryable)
