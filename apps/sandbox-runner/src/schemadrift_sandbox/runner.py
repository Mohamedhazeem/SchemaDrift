"""Isolated sandbox invocation service (T066/T064, FR-029/030, SC-006).

The runner drives a disposable, resource-capped database through a
``ContainerBackend`` port. It performs no real container or network work here:
production adapters implement the protocol, and tests supply fakes. The spec
carries no DSN, credential, or environment variables, and the runner always
destroys the sandbox exactly once.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol, runtime_checkable

DEFAULT_CPU = 2.0
DEFAULT_MEMORY_BYTES = 4 * 1024**3
DEFAULT_WALL_CLOCK_SECONDS = 600
DEFAULT_DISK_BYTES = 10 * 1024**3
DEFAULT_PIDS = 256
DEFAULT_TMPFS_BYTES = 256 * 1024**2

SandboxStatus = Literal["succeeded", "failed"]


@dataclass(frozen=True, slots=True)
class ResourceLimits:
    cpu: float = DEFAULT_CPU
    memory_bytes: int = DEFAULT_MEMORY_BYTES
    wall_clock_seconds: int = DEFAULT_WALL_CLOCK_SECONDS
    disk_bytes: int = DEFAULT_DISK_BYTES
    pids: int = DEFAULT_PIDS
    tmpfs_bytes: int = DEFAULT_TMPFS_BYTES


@dataclass(frozen=True, slots=True)
class SandboxSpec:
    image_digest: str
    fixture_id: str
    resource_limits: ResourceLimits
    network: Literal["none"]
    read_only_root: Literal[True]
    privileged: Literal[False]


@dataclass(frozen=True, slots=True)
class SandboxOutcome:
    status: SandboxStatus
    plans: Mapping[str, Mapping[str, object]]
    error_code: str | None = None


@runtime_checkable
class ContainerBackend(Protocol):
    def create(self, spec: SandboxSpec) -> str: ...

    def apply(self, ref: str, statements: Sequence[bytes]) -> None: ...

    def explain(self, ref: str, query_ids: Sequence[str]) -> Mapping[str, Mapping[str, object]]: ...

    def destroy(self, ref: str) -> None: ...


def run_sandbox(
    backend: ContainerBackend,
    spec: SandboxSpec,
    statements: Sequence[bytes],
    query_ids: Sequence[str],
) -> SandboxOutcome:
    ref = backend.create(spec)
    status: SandboxStatus = "succeeded"
    plans: Mapping[str, Mapping[str, object]] = {}
    error_code: str | None = None
    try:
        backend.apply(ref, statements)
        plans = backend.explain(ref, query_ids)
    except Exception:
        status = "failed"
        error_code = "sandbox_execution_failed"
    finally:
        backend.destroy(ref)
    return SandboxOutcome(status=status, plans=plans, error_code=error_code)


__all__ = [
    "DEFAULT_CPU",
    "DEFAULT_DISK_BYTES",
    "DEFAULT_MEMORY_BYTES",
    "DEFAULT_PIDS",
    "DEFAULT_TMPFS_BYTES",
    "DEFAULT_WALL_CLOCK_SECONDS",
    "ContainerBackend",
    "ResourceLimits",
    "SandboxOutcome",
    "SandboxSpec",
    "SandboxStatus",
    "run_sandbox",
]
