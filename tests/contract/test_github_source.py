from __future__ import annotations

import asyncio
import io
import zipfile
from typing import Any
from uuid import uuid4

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from schemadrift_mcp.tools.repository_source import (
    GitHubAppSource,
    GitHubSourceError,
)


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


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def _handler(request: httpx.Request) -> httpx.Response:
    if request.url.path.endswith("/access_tokens"):
        return httpx.Response(201, json={"token": "inst-token"})
    if "/zipball/" in request.url.path:
        return httpx.Response(200, content=_zip_bytes({"src/app.py": b"print(1)\n"}))
    return httpx.Response(404)


def test_github_source_fetches_and_extracts() -> None:
    source = GitHubAppSource(
        app_id="app-1",
        installation_id="install-1",
        private_key_secret_ref="ref-key",
        secret_resolver=_StaticSecret(_private_key_pem()),
        owner="acme",
        repo="widgets",
        ref="main",
        transport=httpx.MockTransport(_handler),
    )

    archive = asyncio.run(source.fetch(uuid4(), uuid4()))

    assert archive.coverage.file_count == 1
    assert archive.files[0].path == "src/app.py"
    assert archive.files[0].language == "python"
    assert archive.commit_sha


def test_github_source_rejects_bad_token_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "boom"})

    source = GitHubAppSource(
        app_id="app-1",
        installation_id="install-1",
        private_key_secret_ref="ref-key",
        secret_resolver=_StaticSecret(_private_key_pem()),
        owner="acme",
        repo="widgets",
        ref="main",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(GitHubSourceError):
        asyncio.run(source.fetch(uuid4(), uuid4()))


def test_github_source_rejects_traversal_zip() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/access_tokens"):
            return httpx.Response(201, json={"token": "inst-token"})
        return httpx.Response(200, content=_zip_bytes({"../evil.py": b"x"}))

    source = GitHubAppSource(
        app_id="app-1",
        installation_id="install-1",
        private_key_secret_ref="ref-key",
        secret_resolver=_StaticSecret(_private_key_pem()),
        owner="acme",
        repo="widgets",
        ref="main",
        transport=httpx.MockTransport(handler),
    )

    from schemadrift_mcp.tools.repository_source import ArchiveRejectedError

    with pytest.raises(ArchiveRejectedError):
        asyncio.run(source.fetch(uuid4(), uuid4()))