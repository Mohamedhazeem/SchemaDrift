"""GitHub draft pull-request adapters (T075, US6).

``InMemoryGitHubDraftPublisher`` is a deterministic, framework-free fake used by
tests and local runs. It is idempotent on ``idempotency_key``, always produces a
draft pull request, and never stores secrets: the free-text ``body`` is reduced to
a SHA-256 digest so a secret-bearing body can never be echoed from recorded state.

``GitHubHttpDraftPublisher`` is the real adapter. Real GitHub HTTP access is a new
network destination, dependency, and GitHub write permission, so it is escalated
per constitution section 9; the method fails closed and performs no I/O.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from schemadrift_core.application.ports.github import DraftPullRequest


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
        raise EscalatedExternalAdapterError(
            "real GitHub draft pull-request creation is escalated: "
            "it requires a new network destination, dependency, and GitHub write permission"
        )


__all__ = [
    "EscalatedExternalAdapterError",
    "GitHubHttpDraftPublisher",
    "InMemoryGitHubDraftPublisher",
    "RecordedDraftRequest",
]
