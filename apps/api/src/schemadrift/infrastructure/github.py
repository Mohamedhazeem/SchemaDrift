"""GitHub draft pull-request adapters (T075, US6, ADR-0006).

``InMemoryGitHubDraftPublisher`` is a deterministic, framework-free fake used by
tests and local runs. It is idempotent on ``idempotency_key``, always produces a
draft pull request, and never stores secrets: the free-text ``body`` is reduced to
a SHA-256 digest so a secret-bearing body can never be echoed from recorded state.

``GitHubHttpDraftPublisher`` is the real adapter. Real GitHub HTTP access is an
approved egress destination (ADR-0006): it mints a short-lived installation token
from the App private key (referenced by ``secret_ref`` only), creates a *draft*
pull request, and reconciles uncertain outcomes by searching for an existing PR
carrying the idempotency marker before retrying (FR-038). It fails closed when
unconfigured and never persists the private key or token.
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass

import httpx
import jwt

from schemadrift.infrastructure.settings import GitHubSettings, load_github_settings
from schemadrift_core.application.ports.github import DraftPullRequest

_HTTP_TIMEOUT_SECONDS = 30.0
_JWT_EXPIRY_SECONDS = 540
_IDEMPOTENCY_MARKER = "schemadrift-idem"


class EscalatedExternalAdapterError(RuntimeError):
    """Raised when an adapter needs escalated network/dependency/permission approval."""


@dataclass(frozen=True, slots=True)
class RecordedDraftRequest:
    installation_id: str
    owner: str
    repo: str
    base_branch: str
    head_branch: str
    title: str
    body_sha256: str
    idempotency_key: str


def _body_digest(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


class InMemoryGitHubDraftPublisher:
    def __init__(self) -> None:
        self._calls: list[RecordedDraftRequest] = []
        self._by_key: dict[str, DraftPullRequest] = {}
        self._counter = 0

    @property
    def calls(self) -> tuple[RecordedDraftRequest, ...]:
        return tuple(self._calls)

    async def create_draft_pull_request(
        self,
        *,
        installation_id: str,
        owner: str,
        repo: str,
        base_branch: str,
        head_branch: str,
        title: str,
        body: str,
        idempotency_key: str,
    ) -> DraftPullRequest:
        existing = self._by_key.get(idempotency_key)
        if existing is not None:
            return existing
        self._counter += 1
        number = self._counter
        pull_request = DraftPullRequest(
            id=f"pr-{number}",
            number=number,
            url=f"https://github.invalid/{owner}/{repo}/pull/{number}",
            draft=True,
            node_id=f"node-{number}",
        )
        self._calls.append(
            RecordedDraftRequest(
                installation_id=installation_id,
                owner=owner,
                repo=repo,
                base_branch=base_branch,
                head_branch=head_branch,
                title=title,
                body_sha256=_body_digest(body),
                idempotency_key=idempotency_key,
            )
        )
        self._by_key[idempotency_key] = pull_request
        return pull_request


class GitHubHttpDraftPublisher:
    def __init__(
        self,
        *,
        settings: GitHubSettings | None = None,
        secret_resolver: object | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings if settings is not None else load_github_settings()
        self._secret = secret_resolver
        self._transport = transport

    def _require_configured(self) -> GitHubSettings:
        if not self._settings.configured or self._secret is None:
            raise EscalatedExternalAdapterError(
                "real GitHub draft pull-request creation is not configured: "
                "it requires GITHUB_APP_ID, GITHUB_APP_INSTALLATION_ID, and "
                "GITHUB_APP_PRIVATE_KEY_SECRET_REF plus a secret resolver"
            )
        return self._settings

    def _installation_token(self, settings: GitHubSettings) -> str:
        resolve = getattr(self._secret, "resolve", None)
        if resolve is None:
            raise EscalatedExternalAdapterError("secret resolver cannot resolve private key")
        private_key = resolve(str(settings.private_key_secret_ref))
        now = int(time.time())
        app_token = jwt.encode(
            {"iat": now, "exp": now + _JWT_EXPIRY_SECONDS, "iss": settings.app_id},
            private_key,
            algorithm="RS256",
        )
        return str(app_token)

    async def create_draft_pull_request(
        self,
        *,
        installation_id: str,
        owner: str,
        repo: str,
        base_branch: str,
        head_branch: str,
        title: str,
        body: str,
        idempotency_key: str,
    ) -> DraftPullRequest:
        settings = self._require_configured()
        app_token = self._installation_token(settings)
        marker = f"{_IDEMPOTENCY_MARKER}={idempotency_key}"
        async with httpx.AsyncClient(
            timeout=_HTTP_TIMEOUT_SECONDS, transport=self._transport
        ) as client:
            token_response = await client.post(
                f"{settings.api_base}/app/installations/{installation_id}/access_tokens",
                headers={
                    "Authorization": f"Bearer {app_token}",
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                },
            )
            if token_response.status_code != 201:
                raise EscalatedExternalAdapterError("installation token mint failed")
            installation_token = token_response.json()["token"]
            headers = {
                "Authorization": f"Bearer {installation_token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            }
            existing = await self._find_by_marker(client, settings, headers, owner, repo, marker)
            if existing is not None:
                return existing
            create_response = await client.post(
                f"{settings.api_base}/repos/{owner}/{repo}/pulls",
                headers=headers,
                json={
                    "title": f"{title} [{marker}]",
                    "head": head_branch,
                    "base": base_branch,
                    "body": body,
                    "draft": True,
                },
            )
        if create_response.status_code not in (200, 201):
            raise EscalatedExternalAdapterError("draft pull-request creation failed")
        data = create_response.json()
        return DraftPullRequest(
            id=str(data["id"]),
            number=int(data["number"]),
            url=str(data["html_url"]),
            draft=bool(data.get("draft", True)),
            node_id=data.get("node_id"),
        )

    async def _find_by_marker(
        self,
        client: httpx.AsyncClient,
        settings: GitHubSettings,
        headers: dict[str, str],
        owner: str,
        repo: str,
        marker: str,
    ) -> DraftPullRequest | None:
        list_response = await client.get(
            f"{settings.api_base}/repos/{owner}/{repo}/pulls",
            headers=headers,
            params={"state": "all", "per_page": 100},
        )
        if list_response.status_code != 200:
            return None
        for item in list_response.json():
            if marker in str(item.get("title", "")):
                return DraftPullRequest(
                    id=str(item["id"]),
                    number=int(item["number"]),
                    url=str(item["html_url"]),
                    draft=bool(item.get("draft", True)),
                    node_id=item.get("node_id"),
                )
        return None


__all__ = [
    "EscalatedExternalAdapterError",
    "GitHubHttpDraftPublisher",
    "InMemoryGitHubDraftPublisher",
    "RecordedDraftRequest",
]
