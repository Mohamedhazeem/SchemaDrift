from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from schemadrift.infrastructure.github import (
    EscalatedExternalAdapterError,
    GitHubHttpDraftPublisher,
)
from schemadrift.infrastructure.settings import GitHubSettings

_INSTALLATION = "install-1"
_OWNER = "acme"
_REPO = "widgets"


def _private_key_pem() -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return str(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode("utf-8")
    )


class _StaticSecret:
    def __init__(self, value: str) -> None:
        self._value = value

    def resolve(self, secret_ref: str) -> str:
        return self._value


def _settings() -> GitHubSettings:
    return GitHubSettings(
        app_id="app-1",
        installation_id=_INSTALLATION,
        private_key_secret_ref="ref-key",
        api_base="https://api.github.com",
    )


def _create(publisher: Any, **overrides: Any) -> Any:
    kwargs: dict[str, Any] = {
        "installation_id": _INSTALLATION,
        "owner": _OWNER,
        "repo": _REPO,
        "base_branch": "main",
        "head_branch": "schemadrift/drop-legacy-column",
        "title": "Drop legacy column",
        "body": "Automated draft from SchemaDrift analysis.",
        "idempotency_key": "idem-001",
    }
    kwargs.update(overrides)
    return asyncio.run(publisher.create_draft_pull_request(**kwargs))


def test_unconfigured_publisher_fails_closed() -> None:
    publisher = GitHubHttpDraftPublisher(settings=GitHubSettings(None, None, None, "https://x"))
    with pytest.raises(EscalatedExternalAdapterError):
        _create(publisher)


def test_configured_without_resolver_fails_closed() -> None:
    publisher = GitHubHttpDraftPublisher(settings=_settings(), secret_resolver=None)
    with pytest.raises(EscalatedExternalAdapterError):
        _create(publisher)


def test_creates_draft_pull_request() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/access_tokens"):
            return httpx.Response(201, json={"token": "inst-token"})
        if request.url.path.endswith("/pulls") and request.method == "GET":
            return httpx.Response(200, json=[])
        if request.url.path.endswith("/pulls") and request.method == "POST":
            return httpx.Response(
                201,
                json={
                    "id": 42,
                    "number": 7,
                    "html_url": "https://github.com/acme/widgets/pull/7",
                    "draft": True,
                    "node_id": "node-7",
                },
            )
        return httpx.Response(404)

    publisher = GitHubHttpDraftPublisher(
        settings=_settings(),
        secret_resolver=_StaticSecret(_private_key_pem()),
        transport=httpx.MockTransport(handler),
    )

    pr = _create(publisher)

    assert pr.draft is True
    assert pr.number == 7
    assert pr.url.endswith("/7")


def test_reconciles_existing_pr_by_marker() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/access_tokens"):
            return httpx.Response(201, json={"token": "inst-token"})
        if request.url.path.endswith("/pulls") and request.method == "GET":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 99,
                        "number": 3,
                        "html_url": "https://github.com/acme/widgets/pull/3",
                        "draft": True,
                        "node_id": "node-3",
                        "title": "Drop legacy column [schemadrift-idem=idem-001]",
                    }
                ],
            )
        return httpx.Response(500)

    publisher = GitHubHttpDraftPublisher(
        settings=_settings(),
        secret_resolver=_StaticSecret(_private_key_pem()),
        transport=httpx.MockTransport(handler),
    )

    pr = _create(publisher)

    assert pr.number == 3
    assert pr.id == "99"