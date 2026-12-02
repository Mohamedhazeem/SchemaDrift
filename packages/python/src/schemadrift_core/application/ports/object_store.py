"""Framework-free object-storage port (T017).

Objects are addressed by (tenant_id, artifact_key). Implementations MUST scope
every operation to the owning tenant and MUST NOT accept caller-supplied object
keys that escape the tenant prefix. Callers pass already-validated identifiers.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

DEFAULT_URL_TTL_SECONDS = 300
MAX_URL_TTL_SECONDS = 3600


@dataclass(frozen=True, slots=True)
class ObjectRef:
    tenant_id: str
    artifact_key: str


@runtime_checkable
class ObjectStore(Protocol):
    def put_object(
        self,
        tenant_id: str,
        artifact_key: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
    ) -> ObjectRef: ...

    def get_object(self, ref: ObjectRef) -> bytes: ...

    def delete_object(self, ref: ObjectRef) -> None: ...

    def signed_url(
        self,
        ref: ObjectRef,
        *,
        expires_seconds: int = DEFAULT_URL_TTL_SECONDS,
    ) -> str: ...
