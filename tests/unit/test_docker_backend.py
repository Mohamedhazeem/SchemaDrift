from __future__ import annotations

import json
from typing import Any

from schemadrift_sandbox.docker_backend import DockerContainerBackend
from schemadrift_sandbox.runner import ResourceLimits, SandboxSpec


class FakeRunner:
    def __init__(self, explain_output: str = '[{"plan": "seq scan"}]') -> None:
        self.calls: list[list[str]] = []
        self._explain_output = explain_output

    def __call__(self, args: list[str]) -> str:
        self.calls.append(list(args))
        if "run" in args and "-d" in args:
            return "container-123\n"
        if "EXPLAIN" in " ".join(args):
            return self._explain_output
        return ""


def _spec() -> SandboxSpec:
    return SandboxSpec(
        image_digest="sha256:abc",
        fixture_id="fx",
        resource_limits=ResourceLimits(cpu=1.0, memory_bytes=1024, pids=64, tmpfs_bytes=2048),
        network="none",
        read_only_root=True,
        privileged=False,
    )


def test_create_applies_resource_caps() -> None:
    runner = FakeRunner()
    backend = DockerContainerBackend(runner=runner)

    ref = backend.create(_spec())

    assert ref == "container-123"
    run_call = runner.calls[0]
    assert "--network" in run_call and "none" in run_call
    assert "--cpus" in run_call and "1.0" in run_call
    assert "--memory" in run_call and "1024" in run_call
    assert "--pids-limit" in run_call and "64" in run_call
    assert "--read-only" in run_call
    assert "--tmpfs" in run_call and "/tmp:size=2048" in run_call


def test_apply_runs_original_statement_bytes() -> None:
    runner = FakeRunner()
    backend = DockerContainerBackend(runner=runner)

    backend.apply("container-123", [b'{"order":1}'])

    exec_call = next(call for call in runner.calls if "exec" in call)
    assert '{"order":1}' in exec_call


def test_explain_returns_parsed_plan() -> None:
    runner = FakeRunner()
    backend = DockerContainerBackend(runner=runner)

    plans = backend.explain("container-123", ['{"order":1}'])

    assert plans == {'{"order":1}': {"plan": "seq scan"}}
    explain_call = next(call for call in runner.calls if any("EXPLAIN" in part for part in call))
    assert any("EXPLAIN (FORMAT JSON)" in part for part in explain_call)


def test_destroy_removes_container() -> None:
    runner = FakeRunner()
    backend = DockerContainerBackend(runner=runner)

    backend.destroy("container-123")

    assert runner.calls[-1] == ["docker", "rm", "-f", "container-123"]


def test_no_dsn_or_credential_in_commands() -> None:
    runner = FakeRunner()
    backend = DockerContainerBackend(runner=runner)
    backend.create(_spec())
    backend.apply("container-123", [b'{"order":1}'])

    flat: list[Any] = [part for call in runner.calls for part in call]
    assert not any("postgres://" in str(part) or "password=" in str(part).lower() for part in flat)
    assert json.dumps(runner.calls)  # serializable, no secret objects
