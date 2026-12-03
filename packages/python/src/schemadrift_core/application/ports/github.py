"""Framework-free GitHub draft pull-request port (T075, US6).

The only first-release external write is creating a draft pull request behind an
explicit Tier-3 approval. This port is draft-only by interface segregation: it
exposes no merge, close, or update capability. Implementations MUST be idempotent
on ``idempotency_key`` and MUST NOT persist secrets or raw secret-bearing bodies.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class DraftPullRequest:
    id: str
    number: int
    url: str
    draft: bool
    node_id: str | None


@runtime_checkable
class GitHubDraftPublisher(Protocol):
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
    ) -> DraftPullRequest: ...


__all__ = ["DraftPullRequest", "GitHubDraftPublisher"]
