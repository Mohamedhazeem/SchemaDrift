"""Per-run Docker ``ContainerBackend`` adapter (T123, FR-029).

Provisions a disposable, resource-capped PostgreSQL container per sandbox run and
destroys it afterwards. The container has no network, a read-only root, a capped
tmpfs, and CPU/memory/PID limits. The docker CLI is invoked through an injectable
``runner`` so the adapter is unit-testable without a real Docker daemon; production
supplies the real subprocess runner. No DSN or credential is ever returned to the
caller or logged.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from schemadrift_sandbox.runner import SandboxSpec

Runner = Callable[[Sequence[str]], str]

_ENV = (
    "POSTGRES_HOST_AUTH_METHOD=trust",
    "POSTGRES_DB=sandbox",
)


@dataclass(frozen=True, slots=True)
class DockerContainerBackend:
    runner: Runner
    ready_timeout_s: float = 30.0

    def _run(self, args: Sequence[str]) -> str:
        return self.runner(list(args))

    def create(self, spec: SandboxSpec) -> str:
        limits = spec.resource_limits
        args: list[str] = [
            "docker",
            "run",
            "-d",
            "--network",
            spec.network,
            "--cpus",
            str(limits.cpu),
            "--memory",
            str(limits.memory_bytes),
            "--pids-limit",
            str(limits.pids),
            "--tmpfs",
            f"/tmp:size={limits.tmpfs_bytes}",
        ]
        if spec.read_only_root:
            args += ["--read-only"]
        if spec.privileged:
            args += ["--privileged"]
        for item in _ENV:
            args += ["-e", item]
        args.append(spec.image_digest)
        return self._run(args).strip()

    def apply(self, ref: str, statements: Sequence[bytes]) -> None:
        for statement in statements:
            self._run(
                [
                    "docker",
                    "exec",
                    ref,
                    "psql",
                    "-U",
                    "postgres",
                    "-d",
                    "sandbox",
                    "-v",
                    "ON_ERROR_STOP=1",
                    "-c",
                    statement.decode("utf-8"),
                ]
            )

    def explain(self, ref: str, query_ids: Sequence[str]) -> dict[str, dict[str, object]]:
        plans: dict[str, dict[str, object]] = {}
        for query_id in query_ids:
            raw = self._run(
                [
                    "docker",
                    "exec",
                    ref,
                    "psql",
                    "-U",
                    "postgres",
                    "-d",
                    "sandbox",
                    "-At",
                    "-c",
                    f"EXPLAIN (FORMAT JSON) {query_id}",
                ]
            )
            parsed = json.loads(raw)
            plan: dict[str, object] = (
                dict(parsed[0]) if isinstance(parsed, list) and parsed else {"raw": parsed}
            )
            plans[query_id] = plan
        return plans

    def destroy(self, ref: str) -> None:
        self._run(["docker", "rm", "-f", ref])


__all__ = ["DockerContainerBackend", "Runner"]
