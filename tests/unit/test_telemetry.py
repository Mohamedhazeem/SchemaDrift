import pytest

from schemadrift.infrastructure import telemetry


@pytest.fixture
def reset_langfuse(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(telemetry, "_langfuse", None)
    monkeypatch.setattr(telemetry, "_langfuse_ready", False)
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_HOST", raising=False)


def test_opaque_attributes_drops_secret_like_keys() -> None:
    attrs = telemetry.opaque_attributes(
        tenant_id="t1",
        analysis_id="a1",
        password="p",
        token="tok",
        secret="s",
        dsn="postgres://u:p@h/db",
        request_id=None,
    )
    assert attrs == {"tenant_id": "t1", "analysis_id": "a1"}


def test_opaque_attributes_drops_unknown_keys() -> None:
    attrs = telemetry.opaque_attributes(tenant_id="t1", arbitrary="value", latency_ms=12)
    assert attrs == {"tenant_id": "t1", "latency_ms": 12}


def test_langfuse_trace_returns_none_when_keys_blank(reset_langfuse: None) -> None:
    assert telemetry.langfuse_trace("run", tenant_id="t1") is None


def test_langfuse_trace_returns_none_when_only_public_key(
    reset_langfuse: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk")
    assert telemetry.langfuse_trace("run", tenant_id="t1") is None
