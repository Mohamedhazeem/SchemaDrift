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
