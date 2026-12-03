"""Composition helpers that select real vs fake external adapters (ADR-0006).

The default is always the deterministic in-memory fake so the process boots with no
network, credential, or egress. The real GitHub adapters are selected only when the
GitHub App is fully configured; otherwise the fail-closed stub is used and any call
raises a typed escalation error. This module performs no I/O and reads secrets only
by reference name.
"""

from __future__ import annotations

from schemadrift.infrastructure.github import (
    GitHubHttpDraftPublisher,
    InMemoryGitHubDraftPublisher,
)
from schemadrift.infrastructure.settings import GitHubSettings, load_github_settings
from schemadrift_core.application.ports.github import GitHubDraftPublisher


def build_draft_publisher(settings: GitHubSettings | None = None) -> GitHubDraftPublisher:
    resolved = settings if settings is not None else load_github_settings()
    if resolved.configured:
        return GitHubHttpDraftPublisher(settings=resolved)
    return InMemoryGitHubDraftPublisher()


__all__ = ["build_draft_publisher"]
