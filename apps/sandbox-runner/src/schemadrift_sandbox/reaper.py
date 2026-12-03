"""Independent sandbox reaper (T099, FR-029, security.md §6.2).

The reaper is a separate, deterministic process concern: it destroys disposable
sandboxes whose ``cleanup_deadline`` has elapsed and that were never destroyed by
the runner (orphans). It enforces an outer resource TTL (default 1 hour) after
which any orphan MUST be destroyed, and it reports cleanup failures as blocking
alerts so the zero-orphan invariant is never silently violated. The reaper holds
no DSN, credential, or environment variable; it drives the same ``ContainerBackend``
port as the runner and is idempotent (a sandbox is destroyed at most once).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol, runtime_checkable

DEFAULT_OUTER_TTL_SECONDS = 3600


@dataclass(frozen=True, slots=True)
class ExpiredSandbox:
    tenant_id: str
    sandbox_id: str
    ref: str
    cleanup_deadline: datetime


@dataclass(frozen=True, slots=True)
class ReapReport:
    destroyed: tuple[str, ...]
    failed: tuple[tuple[str, str], ...]

    @property
    def ok(self) -> bool:
        return not self.failed


@runtime_checkable
class OrphanStore(Protocol):
    def list_expired(self, now: datetime) -> Sequence[ExpiredSandbox]: ...

    def mark_destroyed(self, tenant_id: str, sandbox_id: str) -> None: ...


@runtime_checkable
class SandboxDestroyer(Protocol):
    def destroy(self, ref: str) -> None: ...


def cleanup_deadline(
    created_at: datetime, requested: datetime, *, outer_ttl_seconds: int = DEFAULT_OUTER_TTL_SECONDS
) -> datetime:
    """Clamp a requested cleanup deadline to the outer TTL hard cap.

    The outer TTL is a ceiling: a sandbox may be reaped earlier, never later than
    ``created_at + outer_ttl_seconds``.
    """
    if outer_ttl_seconds <= 0:
        raise ValueError("outer_ttl_seconds must be positive")
    hard_cap = created_at + timedelta(seconds=outer_ttl_seconds)
    return min(requested, hard_cap)


def reap_orphans(
    backend: SandboxDestroyer,
    store: OrphanStore,
    now: datetime,
    *,
    outer_ttl_seconds: int = DEFAULT_OUTER_TTL_SECONDS,
) -> ReapReport:
    """Destroy every expired orphan and mark it destroyed.

    ``now`` MUST be timezone-aware UTC. A destroy failure is recorded (not raised)
    so the caller can raise a blocking alert; the orphan is left for the next pass.
    """
    if now.tzinfo is None or now.utcoffset() != timedelta(0):
        raise ValueError("now must be timezone-aware UTC")
    destroyed: list[str] = []
    failed: list[tuple[str, str]] = []
    for orphan in store.list_expired(now):
        try:
            backend.destroy(orphan.ref)
        except Exception as exc:  # noqa: BLE001 - failure is reported, not swallowed
            failed.append((orphan.sandbox_id, type(exc).__name__))
            continue
        store.mark_destroyed(orphan.tenant_id, orphan.sandbox_id)
        destroyed.append(orphan.sandbox_id)
    return ReapReport(destroyed=tuple(destroyed), failed=tuple(failed))


__all__ = [
    "DEFAULT_OUTER_TTL_SECONDS",
    "ExpiredSandbox",
    "OrphanStore",
    "ReapReport",
    "SandboxDestroyer",
    "cleanup_deadline",
    "reap_orphans",
]
