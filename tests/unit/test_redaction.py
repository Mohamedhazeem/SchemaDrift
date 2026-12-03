from __future__ import annotations

from schemadrift_core.analysis.evidence.redaction import (
    DEFAULT_RULESET,
    RedactionCategory,
    RedactionRuleset,
    RedactionState,
    redact_text,
)


def test_email_is_redacted() -> None:
    result = redact_text("contact alice@example.com now")

    assert result.redacted
    assert "alice@example.com" not in result.text
    assert RedactionCategory.EMAIL.value in result.categories
    assert result.state is RedactionState.REDACTED


def test_payment_and_gov_id_are_redacted() -> None:
    result = redact_text("card 4111 1111 1111 1111 ssn 123-45-6789")

    assert RedactionCategory.PAYMENT.value in result.categories
    assert RedactionCategory.GOV_ID.value in result.categories
    assert "4111" not in result.text
    assert "123-45-6789" not in result.text


def test_phone_is_redacted() -> None:
    result = redact_text("call +1 (555) 123-4567 today")

    assert RedactionCategory.PHONE.value in result.categories
    assert "555" not in result.text


def test_clean_text_is_not_redacted() -> None:
    result = redact_text("ALTER TABLE users ADD COLUMN age int;")

    assert not result.redacted
    assert result.count == 0
    assert result.state is RedactionState.NOT_REQUIRED


def test_empty_text_is_not_redacted() -> None:
    result = redact_text("")

    assert result.text == ""
    assert result.count == 0


def test_redaction_is_deterministic() -> None:
    text = "email a@b.com and 999-99-9999"
    first = redact_text(text)
    second = redact_text(text)

    assert first.text == second.text
    assert first.categories == second.categories


def test_custom_ruleset_version_is_recorded() -> None:
    ruleset = RedactionRuleset(version="2.0.0", patterns={"email": r"\S+@\S+\.\S+"})
    result = redact_text("x@y.com", ruleset=ruleset)

    assert result.redacted
    assert ruleset.version == "2.0.0"
    assert DEFAULT_RULESET.version == "1.0.0"


def test_multiple_categories_are_sorted() -> None:
    result = redact_text("a@b.com 123-45-6789")

    assert result.categories == tuple(sorted(result.categories))
    assert result.count >= 2
