import asyncio
import json
from uuid import UUID, uuid4

from schemadrift.security.audit import (
    AuditEvent,
    AuditRecord,
    AuditWriter,
    verify_chain,
)


class MemorySink:
    def __init__(self) -> None:
        self.records: list[AuditRecord] = []
        self._last: dict[UUID, bytes] = {}

    async def last_event_hash(self, tenant_id: UUID) -> bytes | None:
        return self._last.get(tenant_id)

    async def append(self, record: AuditRecord) -> None:
        self.records.append(record)
        self._last[record.tenant_id] = record.event_hash


def _record(
    writer: AuditWriter, tenant_id: UUID, event_type: str, **metadata: object
) -> AuditRecord:
    event = AuditEvent(tenant_id=tenant_id, event_type=event_type, metadata=metadata)
    return asyncio.run(writer.record(event))


def test_hash_chain_links_each_event_to_the_previous() -> None:
    sink = MemorySink()
    writer = AuditWriter(sink)
    tenant_id = uuid4()

    first = _record(writer, tenant_id, "analysis_started")
    second = _record(writer, tenant_id, "tool_invoked")
    third = _record(writer, tenant_id, "analysis_completed")

    assert first.previous_event_hash is None
    assert second.previous_event_hash == first.event_hash
    assert third.previous_event_hash == second.event_hash
    assert verify_chain([first, second, third])


def test_tampered_record_is_detected() -> None:
    sink = MemorySink()
    writer = AuditWriter(sink)
    tenant_id = uuid4()

    first = _record(writer, tenant_id, "analysis_started")
    second = _record(writer, tenant_id, "tool_invoked")
    assert verify_chain([first, second])

    tampered = AuditRecord(
        tenant_id=second.tenant_id,
        id=second.id,
        actor_id=second.actor_id,
        analysis_id=second.analysis_id,
        event_type="tool_rejected",
        event_at=second.event_at,
        request_id=second.request_id,
        payload_hash=second.payload_hash,
        metadata=second.metadata,
        previous_event_hash=second.previous_event_hash,
        event_hash=second.event_hash,
    )
    assert not verify_chain([first, tampered])


def test_broken_previous_link_is_detected() -> None:
    sink = MemorySink()
    writer = AuditWriter(sink)
    tenant_id = uuid4()

    first = _record(writer, tenant_id, "analysis_started")
    second = _record(writer, tenant_id, "tool_invoked")

    broken = AuditRecord(
        tenant_id=second.tenant_id,
        id=second.id,
        actor_id=second.actor_id,
        analysis_id=second.analysis_id,
        event_type=second.event_type,
        event_at=second.event_at,
        request_id=second.request_id,
        payload_hash=second.payload_hash,
        metadata=second.metadata,
        previous_event_hash=first.event_hash,
        event_hash=second.event_hash,
    )
    assert not verify_chain([second, broken])


def test_secret_fields_are_redacted_and_absent() -> None:
    sink = MemorySink()
    writer = AuditWriter(sink)
    tenant_id = uuid4()

    record = _record(
        writer,
        tenant_id,
        "connector_configured",
        password="hunter2",
        dsn="postgres://user:pw@host/db",
        api_key="sk-abc123",
        safe_field="visible",
    )

    serialized = json.dumps(record.metadata)
    assert "hunter2" not in serialized
    assert "postgres://user:pw@host/db" not in serialized
    assert "sk-abc123" not in serialized
    assert record.metadata["password"] == "[REDACTED]"
    assert record.metadata["dsn"] == "[REDACTED]"
    assert record.metadata["api_key"] == "[REDACTED]"
    assert record.metadata["safe_field"] == "visible"


def test_tenants_have_independent_genesis_chains() -> None:
    sink = MemorySink()
    writer = AuditWriter(sink)
    tenant_a = uuid4()
    tenant_b = uuid4()

    a1 = _record(writer, tenant_a, "analysis_started")
    b1 = _record(writer, tenant_b, "analysis_started")
    a2 = _record(writer, tenant_a, "analysis_completed")

    assert a1.previous_event_hash is None
    assert b1.previous_event_hash is None
    assert a2.previous_event_hash == a1.event_hash
    assert verify_chain([a1, a2])
    assert verify_chain([b1])
