from __future__ import annotations

import asyncio
import dataclasses
from typing import Any

import pytest

from schemadrift.infrastructure.github import (
    EscalatedExternalAdapterError,
    GitHubHttpDraftPublisher,
    InMemoryGitHubDraftPublisher,
)
from schemadrift_core.application.ports.github import DraftPullRequest, GitHubDraftPublisher

_CANARY = "ghp_CANARY_SECRET_DO_NOT_STORE_9f8e7d6c5b4a3210"


def _create(publisher: Any, **overrides: Any) -> Any:
    kwargs: dict[str, Any] = {
        "installation_id": "install-123",
        "owner": "acme",
        "repo": "widgets",
        "base_branch": "main",
        "head_branch": "schemadrift/drop-legacy-column",
        "title": "Drop legacy column",
        "body": "Automated draft from SchemaDrift analysis.",
        "idempotency_key": "idem-001",
    }
    kwargs.update(overrides)
    return asyncio.run(publisher.create_draft_pull_request(**kwargs))


def test_protocol_exposes_only_create_draft_pull_request() -> None:
    assert hasattr(GitHubDraftPublisher, "create_draft_pull_request")
    for forbidden in ("merge", "close", "update", "merge_pull_request", "close_pull_request"):
        assert not hasattr(GitHubDraftPublisher, forbidden), forbidden


def test_in_memory_publisher_satisfies_protocol() -> None:
    assert isinstance(InMemoryGitHubDraftPublisher(), GitHubDraftPublisher)


def test_draft_pull_request_is_frozen() -> None:
    pr = DraftPullRequest(id="1", number=1, url="u", draft=True, node_id=None)
    with pytest.raises(dataclasses.FrozenInstanceError):
        pr.draft = False  # type: ignore[misc]


def test_created_pull_request_is_always_draft() -> None:
    publisher = InMemoryGitHubDraftPublisher()
    pr = _create(publisher)
    assert pr.draft is True
    assert pr.number >= 1
    assert pr.id
    assert pr.url


def test_same_idempotency_key_returns_same_pr_without_duplicate() -> None:
    publisher = InMemoryGitHubDraftPublisher()
    first = _create(publisher, idempotency_key="idem-dup")
    second = _create(publisher, idempotency_key="idem-dup")
    assert first is second
    assert len(publisher.calls) == 1


def test_distinct_idempotency_keys_create_distinct_prs() -> None:
    publisher = InMemoryGitHubDraftPublisher()
    first = _create(publisher, idempotency_key="idem-a")
    second = _create(publisher, idempotency_key="idem-b")
    assert first is not second
    assert len(publisher.calls) == 2


def test_canary_secret_in_body_is_never_stored_or_echoed() -> None:
    publisher = InMemoryGitHubDraftPublisher()
    pr = _create(publisher, body=f"Please review. {_CANARY}")
    recorded = repr(publisher.calls)
    assert _CANARY not in recorded
    assert _CANARY not in repr(pr)
    assert _CANARY not in repr(publisher)


def test_http_publisher_raises_escalated_error() -> None:
    publisher = GitHubHttpDraftPublisher()
    with pytest.raises(EscalatedExternalAdapterError):
        _create(publisher)
