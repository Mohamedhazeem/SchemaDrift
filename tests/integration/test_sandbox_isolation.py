from __future__ import annotations

from collections.abc import Mapping, Sequence

from schemadrift_sandbox.runner import (
    ContainerBackend,
    ResourceLimits,
    SandboxOutcome,
    SandboxSpec,
    run_sandbox,
)

_SECRET_DSN = "postgres://app:supersecret@prod-db.internal:5432/app"

_STATEMENTS = (
    b"CREATE TABLE orders (id integer PRIMARY KEY);",
    b"ALTER TABLE orders ADD COLUMN note text;",
)
_QUERY_IDS = ("q1", "q2")
_PLANS: dict[str, dict[str, object]] = {
    "q1": {"Node Type": "Seq Scan", "Relation Name": "orders"},
    "q2": {"Node Type": "Index Scan", "Relation Name": "orders"},
}


class _FakeBackend:
    def __init__(self, *, fail_apply: bool = False) -> None:
        self.created: list[SandboxSpec] = []
        self.applied: list[tuple[str, tuple[bytes, ...]]] = []
        self.explained: list[tuple[str, tuple[str, ...]]] = []
        self.destroyed: list[str] = []
        self._fail_apply = fail_apply
        self._counter = 0

    def create(self, spec: SandboxSpec) -> str:
        self.created.append(spec)
        self._counter += 1
        return f"sandbox-{self._counter}"

    def apply(self, ref: str, statements: Sequence[bytes]) -> None:
        self.applied.append((ref, tuple(statements)))
        if self._fail_apply:
            raise RuntimeError("injected apply failure")

    def explain(self, ref: str, query_ids: Sequence[str]) -> Mapping[str, Mapping[str, object]]:
        self.explained.append((ref, tuple(query_ids)))
        return {query_id: dict(_PLANS[query_id]) for query_id in query_ids}

    def destroy(self, ref: str) -> None:
        self.destroyed.append(ref)


def _spec() -> SandboxSpec:
    return SandboxSpec(
        image_digest="sha256:0123456789abcdef",
        fixture_id="synthetic_orders_fixture",
        resource_limits=ResourceLimits(),
        network="none",
        read_only_root=True,
        privileged=False,
    )


def test_spec_is_isolated_and_capped() -> None:
    spec = _spec()

    assert spec.network == "none"
    assert spec.read_only_root is True
    assert spec.privileged is False
    assert spec.resource_limits.cpu == 2.0
    assert spec.resource_limits.memory_bytes == 4 * 1024**3
    assert spec.resource_limits.wall_clock_seconds == 600
    assert spec.resource_limits.disk_bytes > 0


def test_run_sandbox_success_uses_original_bytes_and_plain_plans() -> None:
    backend = _FakeBackend()

    outcome = run_sandbox(backend, _spec(), _STATEMENTS, _QUERY_IDS)

    assert isinstance(backend, ContainerBackend)
    assert isinstance(outcome, SandboxOutcome)
    assert outcome.status == "succeeded"
    assert outcome.error_code is None
    assert outcome.plans == _PLANS
    assert backend.applied[0][1] == _STATEMENTS
    assert backend.explained[0][1] == _QUERY_IDS
    assert backend.destroyed == ["sandbox-1"]


def test_destroy_called_exactly_once_on_failure() -> None:
    backend = _FakeBackend(fail_apply=True)

    outcome = run_sandbox(backend, _spec(), _STATEMENTS, _QUERY_IDS)

    assert outcome.status == "failed"
    assert outcome.error_code is not None
    assert backend.destroyed == ["sandbox-1"]
    assert len(backend.destroyed) == 1


def test_no_secret_in_spec_or_backend_calls() -> None:
    backend = _FakeBackend()

    run_sandbox(backend, _spec(), _STATEMENTS, _QUERY_IDS)

    assert _SECRET_DSN not in repr(backend.created)
    assert _SECRET_DSN not in repr(backend.applied)
    assert _SECRET_DSN not in repr(backend.explained)
    assert _SECRET_DSN not in repr(backend.destroyed)


def test_explain_does_not_execute_analyze() -> None:
    backend = _FakeBackend()

    run_sandbox(backend, _spec(), _STATEMENTS, _QUERY_IDS)

    for _, statements in backend.applied:
        for statement in statements:
            assert b"analyze" not in statement.lower()
    for _, query_ids in backend.explained:
        for query_id in query_ids:
            assert "analyze" not in query_id.lower()
