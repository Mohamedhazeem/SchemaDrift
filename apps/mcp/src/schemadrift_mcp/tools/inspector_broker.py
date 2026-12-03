from __future__ import annotations

import ipaddress
import json
from dataclasses import dataclass
from typing import Any, Protocol, cast
from uuid import UUID

from psycopg import connect as _psycopg_connect

from schemadrift_mcp.registry.manifest import compute_description_hash

TOOL_NAME = "inspect_schema_catalog"
TOOL_VERSION = "1.0.0"
TOOL_DESCRIPTION = (
    "Read fixed, read-only PostgreSQL catalog metadata for allowlisted schemas and objects."
)
TOOL_TIER = 1
TOOL_SCOPE = "catalog:read"
TOOL_TIMEOUT_SECONDS = 30.0
TOOL_OUTPUT_CAP_BYTES = 1_048_576
TOOL_RETRYABLE = "transient"
TOOL_DESCRIPTION_HASH = compute_description_hash(TOOL_DESCRIPTION)

_MIN_MAJOR = 15
_MAX_MAJOR = 18

_READONLY_QUERY = "SHOW transaction_read_only"
_ROLE_ATTRS_QUERY = (
    "SELECT rolsuper, rolbypassrls FROM pg_catalog.pg_roles WHERE rolname = current_user"
)
_WRITE_GRANTS_QUERY = (
    "SELECT table_schema, table_name, privilege_type "
    "FROM information_schema.role_table_grants "
    "WHERE grantee = current_user "
    "AND privilege_type IN ('INSERT','UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER')"
)


class InspectorError(RuntimeError):
    pass


class EndpointBlocked(InspectorError):
    pass


class ConnectionFailure(InspectorError):
    pass


class TlsFailure(InspectorError):
    pass


class UnsupportedServerVersion(InspectorError):
    pass


class QueryTimeout(InspectorError):
    pass


class RoleNotReadOnly(InspectorError):
    pass


class ToolAuthorizationFailure(InspectorError):
    pass


class ToolInputRejected(InspectorError):
    pass


@dataclass(frozen=True, slots=True)
class TargetProfile:
    host: str
    port: int
    dbname: str
    secret_ref: str
    allowed_schemas: tuple[str, ...]
    server_version: str | None


@dataclass(frozen=True, slots=True)
class RolePermissionReport:
    transaction_read_only: bool
    is_superuser: bool
    has_bypassrls: bool
    can_write: bool
    grants: tuple[tuple[str, str, str], ...]


@dataclass(frozen=True, slots=True)
class ToolContext:
    tenant_id: UUID
    analysis_id: UUID


class _Cursor(Protocol):
    def execute(self, query: str, params: tuple[Any, ...] | None = None) -> None: ...

    def fetchone(self) -> tuple[Any, ...] | None: ...

    def fetchall(self) -> list[tuple[Any, ...]]: ...

    def close(self) -> None: ...


class Connection(Protocol):
    def cursor(self) -> _Cursor: ...


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def _is_always_blocked(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return bool(
        ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved
    )


def assert_endpoint_allowed(host: str, port: int, allowlist: frozenset[str]) -> None:
    if not host or port < 1 or port > 65535:
        raise EndpointBlocked(f"invalid endpoint: {host!r}:{port}")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError as exc:
        raise EndpointBlocked(f"non-literal host is not allowed: {host!r}") from exc
    if _is_always_blocked(ip):
        raise EndpointBlocked(f"endpoint category is blocked: {host!r}")
    if not ip.is_global and host not in allowlist:
        raise EndpointBlocked(f"private endpoint is not allowlisted: {host!r}")


def classify_connection_error(exc: Exception) -> InspectorError:
    if isinstance(exc, InspectorError):
        return exc
    name = type(exc).__name__.lower()
    text = str(exc).lower()
    if "timeout" in name or "timed out" in text or "timeout" in text:
        return QueryTimeout(str(exc))
    if "ssl" in name or "tls" in name or "certificate" in name or "ssl" in text:
        return TlsFailure(str(exc))
    if "version" in name or "version" in text:
        return UnsupportedServerVersion(str(exc))
    return ConnectionFailure(str(exc))


def _run_query(
    conn: Connection, statement: str, params: tuple[Any, ...] | None = None
) -> list[tuple[Any, ...]]:
    cursor = conn.cursor()
    try:
        cursor.execute(statement, params)
        return list(cursor.fetchall())
    except InspectorError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise classify_connection_error(exc) from exc
    finally:
        cursor.close()


def verify_role_readonly(conn: Connection) -> RolePermissionReport:
    cursor = conn.cursor()
    try:
        cursor.execute(_READONLY_QUERY)
        readonly_row = cursor.fetchone()
        cursor.execute(_ROLE_ATTRS_QUERY)
        attrs_row = cursor.fetchone()
        cursor.execute(_WRITE_GRANTS_QUERY)
        grant_rows = list(cursor.fetchall())
    except InspectorError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise classify_connection_error(exc) from exc
    finally:
        cursor.close()

    transaction_read_only = bool(
        readonly_row is not None and str(readonly_row[0]).strip().lower() in {"on", "true", "1"}
    )
    is_superuser = bool(attrs_row is not None and attrs_row[0])
    has_bypassrls = bool(attrs_row is not None and len(attrs_row) > 1 and attrs_row[1])
    grants = tuple((str(row[0]), str(row[1]), str(row[2])) for row in grant_rows if len(row) >= 3)
    can_write = is_superuser or not transaction_read_only or bool(grants)
    report = RolePermissionReport(
        transaction_read_only=transaction_read_only,
        is_superuser=is_superuser,
        has_bypassrls=has_bypassrls,
        can_write=can_write,
        grants=grants,
    )
    if not transaction_read_only or is_superuser or has_bypassrls or grants:
        raise RoleNotReadOnly(
            "target role is not provably read-only: "
            f"readonly={transaction_read_only} superuser={is_superuser} "
            f"bypassrls={has_bypassrls} write_grants={len(grants)}"
        )
    return report


def connect_target(
    profile: TargetProfile,
    *,
    password: str,
    allowlist: frozenset[str],
    connect_timeout: int = int(TOOL_TIMEOUT_SECONDS),
) -> Any:
    assert_endpoint_allowed(profile.host, profile.port, allowlist)
    try:
        conn = _psycopg_connect(
            host=profile.host,
            port=profile.port,
            dbname=profile.dbname,
            password=password,
            sslmode="require",
            connect_timeout=connect_timeout,
            application_name="schemadrift-inspector",
        )
    except Exception as exc:  # noqa: BLE001
        raise classify_connection_error(exc) from exc
    verify_role_readonly(cast(Connection, conn))
    return conn
