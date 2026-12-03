"""Tier-3 GitHub draft pull-request graph (FR-036/037/038/046, SC-006/007, T072/T076).

Wires the only first-release external write behind a durable approval gate. The
``request_github_draft_pr`` node persists a canonical action payload and raises
``interrupt`` *before* any external call. The ``resume_after_approval`` node
re-authorizes the thread, reloads the approval, revalidates the exact action hash,
honours expiry, and only then creates the draft pull request idempotently. The
graph performs no network I/O itself: the publisher is an injected port and the
real GitHub HTTP adapter is escalated per constitution section 9.
"""

from __future__ import annotations

from schemadrift.agent.approvals import (
    AmbiguousExternalOutcome,
    ApprovalAccessDenied,
    ApprovalStore,
    ExternalWriteAuthorizer,
    InMemoryApprovalStore,
    PRFlowState,
    Reconciler,
    RequesterCannotDecide,
    decide,
)
from schemadrift.agent.builder import build_graph

__all__ = [
    "AmbiguousExternalOutcome",
    "ApprovalAccessDenied",
    "ApprovalStore",
    "ExternalWriteAuthorizer",
    "InMemoryApprovalStore",
    "PRFlowState",
    "Reconciler",
    "RequesterCannotDecide",
    "build_graph",
    "decide",
]
