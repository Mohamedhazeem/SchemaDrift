from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from schemadrift_sandbox.reaper import (
    DEFAULT_OUTER_TTL_SECONDS,
    ExpiredSandbox,
    ReapReport,
    cleanup_deadline,
    reap_orphans,
)


class FakeBackend:
    def __init__(self, fail_refs: set[str] | None = None) -> None:
        self.destroyed: list[str] = []
        self._fail_refs = fail_refs or set()

    def destroy(self, ref: str) -> None:
        if ref in self._fail_refs:
            raise RuntimeError("destroy_failed")
        self.destroyed.append(ref)


class FakeStore:
    def __init__(self, expired: list[ExpiredSandbox]) -> None:
        self._expired = expired
        self.marked: list[tuple[str, str]] = []

    def list_expired(self, now: datetime) -> list[ExpiredSandbox]:
        return list(self._expired)

    def mark_destroyed(self, tenant_id: str, sandbox_id: str) -> None:
        self.marked.append((tenant_id, sandbox_id))


def _orphan(ref: str, *, deadline: datetime) -> ExpiredSandbox:
    return ExpiredSandbox(
        tenant_id="tenant-a",
        sandbox_id=ref,
        ref=ref,
        cleanup_deadline=deadline,
    )


def test_cleanup_deadline_is_clamped_to_outer_ttl() -> None:
    created = datetime(2026, 1, 1, tzinfo=UTC)
    requested = created + timedelta(hours=5)

    deadline = cleanup_deadline(created, requested)

    assert deadline == created + timedelta(seconds=DEFAULT_OUTER_TTL_SECONDS)


def test_cleanup_deadline_keeps_earlier_request() -> None:
    created = datetime(2026, 1, 1, tzinfo=UTC)
    requested = created + timedelta(minutes=10)

    assert cleanup_deadline(created, requested) == requested


def test_cleanup_deadline_rejects_non_positive_ttl() -> None:
    created = datetime(2026, 1, 1, tzinfo=UTC)
    with pytest.raises(ValueError):
        cleanup_deadline(created, created, outer_ttl_seconds=0)


def test_reap_destroys_and_marks_every_orphan() -> None:
    now = datetime(2026, 1, 1, 2, tzinfo=UTC)
    orphans = [
        _orphan("ref-1", deadline=now - timedelta(minutes=1)),
        _orphan("ref-2", deadline=now - timedelta(minutes=2)),
    ]
    backend = FakeBackend()
    store = FakeStore(orphans)

    report = reap_orphans(backend, store, now)

    assert report == ReapReport(destroyed=("ref-1", "ref-2"), failed=())
    assert backend.destroyed == ["ref-1", "ref-2"]
    assert store.marked == [("tenant-a", "ref-1"), ("tenant-a", "ref-2")]
    assert report.ok


def test_reap_reports_failure_without_marking() -> None:
    now = datetime(2026, 1, 1, 2, tzinfo=UTC)
    orphans = [
        _orphan("ref-ok", deadline=now - timedelta(minutes=1)),
        _orphan("ref-bad", deadline=now - timedelta(minutes=1)),
    ]
    backend = FakeBackend(fail_refs={"ref-bad"})
    store = FakeStore(orphans)

    report = reap_orphans(backend, store, now)

    assert report.destroyed == ("ref-ok",)
    assert report.failed == (("ref-bad", "RuntimeError"),)
    assert not report.ok
    assert store.marked == [("tenant-a", "ref-ok")]


def test_reap_is_noop_when_nothing_expired() -> None:
    now = datetime(2026, 1, 1, 2, tzinfo=UTC)
    backend = FakeBackend()
    store = FakeStore([])

    report = reap_orphans(backend, store, now)

    assert report == ReapReport(destroyed=(), failed=())
    assert backend.destroyed == []


def test_reap_requires_utc_now() -> None:
    naive = datetime(2026, 1, 1, 2)
    with pytest.raises(ValueError):
        reap_orphans(FakeBackend(), FakeStore([]), naive)
