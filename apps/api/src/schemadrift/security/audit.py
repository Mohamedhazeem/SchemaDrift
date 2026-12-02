"""Append-only audit writer with a per-tenant hash chain (T021).

Each event carries ``previous_event_hash`` and ``event_hash`` where
``event_hash = SHA256(canonical_event_without_hash || previous_event_hash)``
(security.md §10). Events are serialized per tenant so concurrent writers cannot
race the chain. The persisted ``app.audit_events`` table is INSERT/SELECT-only for
the application and audit-writer roles (migration 0008); this service never updates,
deletes, or truncates, and never logs or persists secret values.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol, runtime_checkable
from uuid import UUID, uuid4

_REDACTED = "[REDACTED]"
_SECRET_MARKERS = (
    "password",
    "secret",
    "token",
    "dsn",
    "api_key",
    "apikey",
    "authorization",
    "credential",
    "private_key",
)


def _is_secret_key(key: str) -> bool:
    lowered = key.lower()
    return any(marker in lowered for marker in _SECRET_MARKERS)


def redact_metadata(metadata: Mapping[str, Any]) -> dict[str, Any]:
    return {
        str(key): _REDACTED if _is_secret_key(str(key)) else value
        for key, value in metadata.items()
    }


def _canonical_bytes(payload: Mapping[str, Any]) -> bytes:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return encoded.encode("utf-8")


def _rfc3339(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _optional(value: UUID | None) -> str | None:
    return str(value) if value is not None else None


@dataclass(frozen=True, slots=True)
class AuditEvent:
    tenant_id: UUID
    event_type: str
    actor_id: UUID | None = None
    analysis_id: UUID | None = None
    request_id: UUID | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)
    event_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class AuditRecord:
    tenant_id: UUID
    id: UUID
    actor_id: UUID | None
    analysis_id: UUID | None
    event_type: str
    event_at: datetime
    request_id: UUID | None
    payload_hash: bytes
    metadata: dict[str, Any]
    previous_event_hash: bytes | None
    event_hash: bytes


def _body(
    *,
    tenant_id: UUID,
    record_id: UUID,
    actor_id: UUID | None,
    analysis_id: UUID | None,
    event_type: str,
    event_at: datetime,
    request_id: UUID | None,
    payload_hash: bytes,
    metadata: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "tenant_id": str(tenant_id),
        "id": str(record_id),
        "actor_id": _optional(actor_id),
        "analysis_id": _optional(analysis_id),
        "event_type": event_type,
        "event_at": _rfc3339(event_at),
        "request_id": _optional(request_id),
        "payload_hash": payload_hash.hex(),
        "metadata": dict(metadata),
    }


def _event_hash(body: Mapping[str, Any], previous: bytes | None) -> bytes:
    return hashlib.sha256(_canonical_bytes(body) + (previous or b"")).digest()


def _build_record(
    event: AuditEvent, previous: bytes | None, record_id: UUID, now: datetime
) -> AuditRecord:
    metadata = redact_metadata(event.metadata)
    event_at = event.event_at or now
    payload_hash = hashlib.sha256(_canonical_bytes(metadata)).digest()
    body = _body(
        tenant_id=event.tenant_id,
        record_id=record_id,
        actor_id=event.actor_id,
        analysis_id=event.analysis_id,
        event_type=event.event_type,
        event_at=event_at,
        request_id=event.request_id,
        payload_hash=payload_hash,
        metadata=metadata,
    )
    return AuditRecord(
        tenant_id=event.tenant_id,
        id=record_id,
        actor_id=event.actor_id,
        analysis_id=event.analysis_id,
        event_type=event.event_type,
        event_at=event_at,
        request_id=event.request_id,
        payload_hash=payload_hash,
        metadata=metadata,
        previous_event_hash=previous,
        event_hash=_event_hash(body, previous),
    )


def _record_body(record: AuditRecord) -> dict[str, Any]:
    return _body(
        tenant_id=record.tenant_id,
        record_id=record.id,
        actor_id=record.actor_id,
        analysis_id=record.analysis_id,
        event_type=record.event_type,
        event_at=record.event_at,
        request_id=record.request_id,
        payload_hash=record.payload_hash,
        metadata=record.metadata,
    )


def verify_chain(records: Sequence[AuditRecord]) -> bool:
    previous: bytes | None = None
    for record in records:
        if record.previous_event_hash != previous:
            return False
        if hashlib.sha256(_canonical_bytes(record.metadata)).digest() != record.payload_hash:
            return False
        if _event_hash(_record_body(record), previous) != record.event_hash:
            return False
        previous = record.event_hash
    return True


@runtime_checkable
class AuditSink(Protocol):
    """Persistence port for audit records; the database adapter lives elsewhere."""

    async def last_event_hash(self, tenant_id: UUID) -> bytes | None: ...

    async def append(self, record: AuditRecord) -> None: ...


class AuditWriter:
    """Serialize audit appends per tenant and maintain the hash chain."""

    def __init__(self, sink: AuditSink) -> None:
        self._sink = sink
        self._locks: dict[UUID, asyncio.Lock] = {}

    def _lock_for(self, tenant_id: UUID) -> asyncio.Lock:
        lock = self._locks.get(tenant_id)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[tenant_id] = lock
        return lock

    async def record(self, event: AuditEvent) -> AuditRecord:
        lock = self._lock_for(event.tenant_id)
        async with lock:
            previous = await self._sink.last_event_hash(event.tenant_id)
            record = _build_record(event, previous, uuid4(), datetime.now(UTC))
            await self._sink.append(record)
            return record


__all__ = [
    "AuditEvent",
    "AuditRecord",
    "AuditSink",
    "AuditWriter",
    "redact_metadata",
    "verify_chain",
]
