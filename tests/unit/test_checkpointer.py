import asyncio
from typing import Any
from uuid import UUID, uuid4

import pytest

from schemadrift.agent.checkpointer import (
    AnalysisAuthorizer,
    CheckpointAccessDenied,
    TenantAwareCheckpointer,
    build_thread_id,
    parse_thread_id,
)


class RecordingSaver:
    def __init__(self) -> None:
        self.get_tuple_calls: list[dict[str, Any]] = []

    def get_tuple(self, config: dict[str, Any]) -> str:
        self.get_tuple_calls.append(config)
        return "checkpoint-tuple"


class AllowOneTenant:
    def __init__(self, allowed: UUID) -> None:
        self._allowed = allowed

    def authorize(self, tenant_id: UUID, analysis_id: UUID) -> None:
        if tenant_id != self._allowed:
            raise CheckpointAccessDenied("cross-tenant checkpoint access")


def _config(tenant_id: UUID, analysis_id: UUID) -> dict[str, Any]:
    return {"configurable": {"thread_id": build_thread_id(tenant_id, analysis_id)}}


def test_build_thread_id_uses_tenant_analysis_format() -> None:
    tenant_id = uuid4()
    analysis_id = uuid4()
    thread_id = build_thread_id(tenant_id, analysis_id)
    assert thread_id == f"{tenant_id}:{analysis_id}"


def test_parse_thread_id_round_trips() -> None:
    tenant_id = uuid4()
    analysis_id = uuid4()
    assert parse_thread_id(build_thread_id(tenant_id, analysis_id)) == (tenant_id, analysis_id)


@pytest.mark.parametrize(
    "thread_id",
    ["", "no-separator", f"{uuid4()}:", f":{uuid4()}", f"{uuid4()}:{uuid4()}:extra", "a:b"],
)
def test_parse_thread_id_rejects_malformed(thread_id: str) -> None:
    with pytest.raises(CheckpointAccessDenied):
        parse_thread_id(thread_id)


def test_wrong_tenant_is_rejected_before_resume() -> None:
    saver = RecordingSaver()
    allowed = uuid4()
    attacker = uuid4()
    analysis_id = uuid4()
    checkpointer = TenantAwareCheckpointer(saver, AllowOneTenant(allowed))

    with pytest.raises(CheckpointAccessDenied):
        checkpointer.get_tuple(_config(attacker, analysis_id))

    assert saver.get_tuple_calls == []


def test_authorized_tenant_reaches_the_wrapped_saver() -> None:
    saver = RecordingSaver()
    tenant_id = uuid4()
    analysis_id = uuid4()
    checkpointer = TenantAwareCheckpointer(saver, AllowOneTenant(tenant_id))
    config = _config(tenant_id, analysis_id)

    assert checkpointer.get_tuple(config) == "checkpoint-tuple"
    assert saver.get_tuple_calls == [config]


def test_missing_thread_is_rejected_before_resume() -> None:
    saver = RecordingSaver()
    checkpointer = TenantAwareCheckpointer(saver, AllowOneTenant(uuid4()))

    with pytest.raises(CheckpointAccessDenied):
        checkpointer.get_tuple({"configurable": {}})

    assert saver.get_tuple_calls == []


def test_authorizer_protocol_is_satisfied() -> None:
    assert isinstance(AllowOneTenant(uuid4()), AnalysisAuthorizer)


class FullRecordingSaver:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def get_tuple(self, config: dict[str, Any]) -> str:
        self.calls.append("get_tuple")
        return "checkpoint-tuple"

    def list(
        self,
        config: dict[str, Any],
        *,
        filter: dict[str, Any] | None = None,
        before: dict[str, Any] | None = None,
        limit: int | None = None,
    ) -> Any:
        self.calls.append("list")
        return iter(())

    def put(
        self,
        config: dict[str, Any],
        checkpoint: Any,
        metadata: Any,
        new_versions: Any,
    ) -> dict[str, Any]:
        self.calls.append("put")
        return config

    def put_writes(
        self,
        config: dict[str, Any],
        writes: Any,
        task_id: str,
        task_path: str = "",
    ) -> None:
        self.calls.append("put_writes")

    def alist(
        self,
        config: dict[str, Any],
        *,
        filter: dict[str, Any] | None = None,
        before: dict[str, Any] | None = None,
        limit: int | None = None,
    ) -> Any:
        self.calls.append("alist")

        async def _gen() -> Any:
            yield "checkpoint-tuple"

        return _gen()

    async def aget_tuple(self, config: dict[str, Any]) -> str | None:
        self.calls.append("aget_tuple")
        return None

    async def aput(
        self,
        config: dict[str, Any],
        checkpoint: Any,
        metadata: Any,
        new_versions: Any,
    ) -> dict[str, Any]:
        self.calls.append("aput")
        return config

    async def aput_writes(
        self,
        config: dict[str, Any],
        writes: Any,
        task_id: str,
        task_path: str = "",
    ) -> None:
        self.calls.append("aput_writes")


def _invoke_entrypoint(name: str, checkpointer: TenantAwareCheckpointer, config: Any) -> Any:
    if name == "get_tuple":
        return checkpointer.get_tuple(config)
    if name == "list":
        return checkpointer.list(config)
    if name == "put":
        return checkpointer.put(config, {}, {}, {})
    if name == "put_writes":
        return checkpointer.put_writes(config, [], "task")
    if name == "aget_tuple":
        return asyncio.run(checkpointer.aget_tuple(config))
    if name == "aput":
        return asyncio.run(checkpointer.aput(config, {}, {}, {}))
    if name == "aput_writes":
        return asyncio.run(checkpointer.aput_writes(config, [], "task"))
    if name == "alist":
        return checkpointer.alist(config)
    if name == "authorize_thread":
        return checkpointer.authorize_thread(config)
    raise AssertionError(f"unknown entrypoint: {name}")


def test_alist_authorizes_before_iteration() -> None:
    saver = FullRecordingSaver()
    allowed = uuid4()
    attacker = uuid4()
    analysis_id = uuid4()
    checkpointer = TenantAwareCheckpointer(saver, AllowOneTenant(allowed))

    with pytest.raises(CheckpointAccessDenied):
        checkpointer.alist(_config(attacker, analysis_id))

    assert saver.calls == []


def test_alist_delegates_to_inner_for_authorized_tenant() -> None:
    saver = FullRecordingSaver()
    tenant_id = uuid4()
    analysis_id = uuid4()
    checkpointer = TenantAwareCheckpointer(saver, AllowOneTenant(tenant_id))
    config = _config(tenant_id, analysis_id)

    async def _collect() -> list[Any]:
        return [item async for item in checkpointer.alist(config)]

    assert asyncio.run(_collect()) == ["checkpoint-tuple"]
    assert saver.calls == ["alist"]


@pytest.mark.parametrize("entrypoint", ["list", "put", "put_writes", "aget_tuple", "aput_writes"])
def test_denied_before_inner(entrypoint: str) -> None:
    saver = FullRecordingSaver()
    allowed = uuid4()
    attacker = uuid4()
    analysis_id = uuid4()
    checkpointer = TenantAwareCheckpointer(saver, AllowOneTenant(allowed))

    with pytest.raises(CheckpointAccessDenied):
        _invoke_entrypoint(entrypoint, checkpointer, _config(attacker, analysis_id))

    assert saver.calls == []


def test_resume_authorization_rejects_wrong_tenant() -> None:
    saver = FullRecordingSaver()
    allowed = uuid4()
    attacker = uuid4()
    analysis_id = uuid4()
    checkpointer = TenantAwareCheckpointer(saver, AllowOneTenant(allowed))

    with pytest.raises(CheckpointAccessDenied):
        checkpointer.authorize_thread(_config(attacker, analysis_id))

    assert saver.calls == []


def test_authorize_thread_returns_ids_for_authorized_tenant() -> None:
    saver = FullRecordingSaver()
    tenant_id = uuid4()
    analysis_id = uuid4()
    checkpointer = TenantAwareCheckpointer(saver, AllowOneTenant(tenant_id))

    assert checkpointer.authorize_thread(_config(tenant_id, analysis_id)) == (
        tenant_id,
        analysis_id,
    )
    assert saver.calls == []


@pytest.mark.parametrize(
    "entrypoint",
    [
        "get_tuple",
        "list",
        "put",
        "put_writes",
        "aget_tuple",
        "aput",
        "aput_writes",
        "alist",
        "authorize_thread",
    ],
)
@pytest.mark.parametrize(
    "bad_config",
    [
        {},
        "not-a-mapping",
        {"configurable": {}},
        {"configurable": {"thread_id": ""}},
        {"configurable": {"thread_id": "no-separator"}},
        {"configurable": {"thread_id": f"{uuid4()}:"}},
        {"configurable": {"thread_id": f":{uuid4()}"}},
        {"configurable": {"thread_id": f"{uuid4()}:{uuid4()}:extra"}},
        {"configurable": {"thread_id": "a:b"}},
    ],
)
def test_malformed_thread_rejected_on_every_entrypoint(entrypoint: str, bad_config: Any) -> None:
    saver = FullRecordingSaver()
    checkpointer = TenantAwareCheckpointer(saver, AllowOneTenant(uuid4()))

    with pytest.raises(CheckpointAccessDenied):
        _invoke_entrypoint(entrypoint, checkpointer, bad_config)

    assert saver.calls == []
