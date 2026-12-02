from __future__ import annotations

import importlib
import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

_OPAQUE_KEYS = frozenset(
    {
        "tenant_id",
        "analysis_id",
        "request_id",
        "trace_id",
        "tool_name",
        "tool_version",
        "latency_ms",
        "status",
        "error_code",
        "model_id",
        "token_count",
    }
)

_provider: Any = None
_provider_ready = False
_langfuse: Any = None
_langfuse_ready = False


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _blank(value: str | None) -> bool:
    return value is None or not value.strip()


class _NoopSpan:
    def set_attribute(self, key: str, value: Any) -> None:
        return None

    def set_status(self, *args: Any, **kwargs: Any) -> None:
        return None

    def record_exception(self, *args: Any, **kwargs: Any) -> None:
        return None

    def add_event(self, *args: Any, **kwargs: Any) -> None:
        return None

    def end(self) -> None:
        return None

    def is_recording(self) -> bool:
        return False

    def __enter__(self) -> _NoopSpan:
        return self

    def __exit__(self, *args: Any) -> None:
        return None


class _NoopTracer:
    @contextmanager
    def start_as_current_span(self, name: str, *args: Any, **kwargs: Any) -> Iterator[_NoopSpan]:
        yield _NoopSpan()


def _init_provider() -> Any:
    global _provider, _provider_ready
    if _provider_ready:
        return _provider
    _provider_ready = True
    endpoint = _env("OTEL_EXPORTER_OTLP_ENDPOINT") or _env("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
    if not endpoint:
        return None
    try:
        trace = importlib.import_module("opentelemetry.trace")
        exporter = importlib.import_module("opentelemetry.exporter.otlp.proto.http.trace_exporter")
        resources = importlib.import_module("opentelemetry.sdk.resources")
        sdk_trace = importlib.import_module("opentelemetry.sdk.trace")
        export = importlib.import_module("opentelemetry.sdk.trace.export")
    except Exception:
        return None
    service = _env("OTEL_SERVICE_NAME") or "schemadrift-api"
    provider = sdk_trace.TracerProvider(
        resource=resources.Resource.create({"service.name": service})
    )
    provider.add_span_processor(
        export.BatchSpanProcessor(exporter.OTLPSpanExporter(endpoint=endpoint))
    )
    trace.set_tracer_provider(provider)
    _provider = provider
    return provider


def get_tracer(name: str) -> Any:
    _init_provider()
    try:
        trace = importlib.import_module("opentelemetry.trace")
    except Exception:
        return _NoopTracer()
    return trace.get_tracer(name)


def opaque_attributes(**fields: Any) -> dict[str, Any]:
    return {
        key: value for key, value in fields.items() if key in _OPAQUE_KEYS and value is not None
    }


def _langfuse_client() -> Any:
    global _langfuse, _langfuse_ready
    if _langfuse_ready:
        return _langfuse
    _langfuse_ready = True
    public_key = _env("LANGFUSE_PUBLIC_KEY")
    secret_key = _env("LANGFUSE_SECRET_KEY")
    if _blank(public_key) or _blank(secret_key):
        return None
    try:
        langfuse = importlib.import_module("langfuse")
    except Exception:
        return None
    host = _env("LANGFUSE_HOST")
    _langfuse = langfuse.Langfuse(public_key=public_key, secret_key=secret_key, host=host or None)
    return _langfuse


def langfuse_trace(name: str, **fields: Any) -> Any:
    client = _langfuse_client()
    if client is None:
        return None
    metadata = opaque_attributes(**fields)
    try:
        return client.trace(name=name, metadata=metadata)
    except Exception:
        return None


def langfuse_flush() -> None:
    client = _langfuse
    if client is None:
        return None
    try:
        client.flush()
    except Exception:
        return None
    return None


__all__ = [
    "get_tracer",
    "langfuse_flush",
    "langfuse_trace",
    "opaque_attributes",
]
