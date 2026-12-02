from __future__ import annotations

import hashlib
import ipaddress
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol, cast
from uuid import UUID, uuid4

from psycopg import connect as _psycopg_connect
from pydantic import BaseModel, ConfigDict, ValidationError

from schemadrift_core.domain.evidence import Evidence, EvidenceType, EvidenceValidity
from schemadrift_mcp.auth.scope import ScopeError, require_allowed_identifier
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
_DEFAULT_CATALOG_PATH = (
    Path(__file__).resolve().parents[5] / "db" / "query_templates" / "catalog.sql"
)
_MARKER = re.compile(r"(?m)^--\s*name:\s*")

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

_TABLE_COLUMNS = (
    "table_oid",
    "schema_name",
    "table_name",
    "relkind",
    "owner_oid",
    "row_security",
    "force_row_security",
    "estimated_rows",
    "total_size",
)
_COLUMN_COLUMNS = (
    "schema_name",
    "table_name",
    "column_name",
    "column_number",
    "data_type",
    "not_null",
    "identity_kind",
    "default_expr",
    "generated_kind",
)
_INDEX_COLUMNS = (
    "schema_name",
    "table_name",
    "index_name",
    "index_oid",
    "index_definition",
    "access_method",
    "is_unique",
    "is_primary",
    "is_valid",
    "index_size_bytes",
)
_CONSTRAINT_COLUMNS = (
    "schema_name",
    "table_name",
    "constraint_name",
    "constraint_type",
    "constraint_definition",
    "is_validated",
    "foreign_table_schema",
    "foreign_table_name",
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


class InspectSchemaCatalogInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    profile_id: UUID
    allowed_schemas: tuple[str, ...]
    object_ids: tuple[str, ...]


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


def load_catalog_templates(path: Path | str) -> dict[str, str]:
    text = Path(path).read_text(encoding="utf-8")
    parts = _MARKER.split(text)
    templates: dict[str, str] = {}
    for part in parts[1:]:
        lines = part.splitlines()
        name = lines[0].strip()
        body = "\n".join(lines[1:]).strip()
        templates[name] = body
    return templates


def _require_templates(templates: Mapping[str, str]) -> None:
    for required in ("server_version", "tables", "columns", "indexes", "constraints"):
        if required not in templates:
            raise InspectorError(f"catalog templates missing {required!r}")


def _read_server_version(conn: Connection, templates: Mapping[str, str]) -> tuple[str, int]:
    cursor = conn.cursor()
    try:
        cursor.execute(templates["server_version"])
        row = cursor.fetchone()
    except InspectorError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise classify_connection_error(exc) from exc
    finally:
        cursor.close()
    if row is None or len(row) < 2:
        raise ConnectionFailure("server version unavailable")
    return str(row[0]), int(row[1])


def _check_supported_version(server_version_num: int) -> None:
    major = server_version_num // 10000
    if major < _MIN_MAJOR or major > _MAX_MAJOR:
        raise UnsupportedServerVersion(
            f"unsupported PostgreSQL major version: {major} (supported {_MIN_MAJOR}-{_MAX_MAJOR})"
        )


def _parse_object_ids(
    object_ids: tuple[str, ...], allowed_schemas: frozenset[str]
) -> list[tuple[str, str]]:
    parsed: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for obj in object_ids:
        schema, sep, table = obj.partition(".")
        if not sep or not schema or not table or "." in table:
            raise ScopeError(f"invalid object id: {obj!r}")
        require_allowed_identifier(schema, allowed_schemas, "schema")
        require_allowed_identifier(table, frozenset({table}), "relation")
        key = (schema, table)
        if key in seen:
            continue
        seen.add(key)
        parsed.append(key)
    return parsed


def _rows_as_dicts(rows: list[tuple[Any, ...]], columns: tuple[str, ...]) -> list[dict[str, Any]]:
    return [dict(zip(columns, row, strict=False)) for row in rows]


def _build_evidence(
    *,
    tenant_id: UUID,
    analysis_id: UUID,
    profile: TargetProfile,
    profile_id: UUID | None,
    schema: str,
    table: str,
    table_row: tuple[Any, ...] | None,
    column_rows: list[tuple[Any, ...]],
    index_rows: list[tuple[Any, ...]],
    constraint_rows: list[tuple[Any, ...]],
    server_version: str,
    observed_at: datetime,
) -> Evidence:
    structured: dict[str, Any] = {
        "schema": schema,
        "table": table,
        "table_meta": (dict(zip(_TABLE_COLUMNS, table_row, strict=False)) if table_row else None),
        "columns": _rows_as_dicts(column_rows, _COLUMN_COLUMNS),
        "indexes": _rows_as_dicts(index_rows, _INDEX_COLUMNS),
        "constraints": _rows_as_dicts(constraint_rows, _CONSTRAINT_COLUMNS),
    }
    if table_row is None or not column_rows:
        validity = EvidenceValidity.PARTIAL
    else:
        validity = EvidenceValidity.VALID
    source_ref: dict[str, Any] = {
        "kind": "postgres_catalog",
        "host": profile.host,
        "port": profile.port,
        "dbname": profile.dbname,
        "schema": schema,
        "table": table,
    }
    if profile_id is not None:
        source_ref["profile_id"] = str(profile_id)
    return Evidence(
        tenant_id=tenant_id,
        id=uuid4(),
        analysis_id=analysis_id,
        evidence_type=EvidenceType.CATALOG,
        source_ref=source_ref,
        observed_at=observed_at,
        source_version=server_version,
        content_hash=hashlib.sha256(_canonical(structured).encode("utf-8")).digest(),
        redacted_excerpt=None,
        structured_value=structured,
        validity=validity,
        created_at=observed_at,
    )


def inspect_schema_catalog(
    conn: Connection,
    profile: TargetProfile,
    object_ids: tuple[str, ...],
    *,
    tenant_id: UUID,
    analysis_id: UUID,
    profile_id: UUID | None = None,
    templates: Mapping[str, str] | None = None,
    observed_at: datetime | None = None,
) -> tuple[Evidence, ...]:
    resolved = load_catalog_templates(_DEFAULT_CATALOG_PATH) if templates is None else templates
    _require_templates(resolved)
    allowed_schemas = frozenset(profile.allowed_schemas)
    parsed = _parse_object_ids(object_ids, allowed_schemas)
    observed = observed_at if observed_at is not None else datetime.now(UTC)
    server_version, server_version_num = _read_server_version(conn, resolved)
    _check_supported_version(server_version_num)

    by_schema: dict[str, list[str]] = {}
    for schema, table in parsed:
        by_schema.setdefault(schema, []).append(table)

    evidence: list[Evidence] = []
    for schema in profile.allowed_schemas:
        tables = by_schema.get(schema)
        if not tables:
            continue
        table_rows = _run_query(conn, resolved["tables"], (schema,))
        meta_by_name: dict[str, tuple[Any, ...]] = {}
        for row in table_rows:
            if len(row) >= 3:
                meta_by_name[str(row[2])] = row
        for table in tables:
            column_rows = _run_query(conn, resolved["columns"], (schema, table))
            index_rows = _run_query(conn, resolved["indexes"], (schema, table))
            constraint_rows = _run_query(conn, resolved["constraints"], (schema, table))
            evidence.append(
                _build_evidence(
                    tenant_id=tenant_id,
                    analysis_id=analysis_id,
                    profile=profile,
                    profile_id=profile_id,
                    schema=schema,
                    table=table,
                    table_row=meta_by_name.get(table),
                    column_rows=column_rows,
                    index_rows=index_rows,
                    constraint_rows=constraint_rows,
                    server_version=server_version,
                    observed_at=observed,
                )
            )
    return tuple(evidence)


def execute_inspect_schema_catalog(
    conn: Connection,
    profile: TargetProfile,
    raw: Mapping[str, object],
    context: ToolContext,
    binding: ToolContext,
    *,
    observed_at: datetime | None = None,
) -> tuple[Evidence, ...]:
    try:
        payload = InspectSchemaCatalogInput.model_validate(raw)
    except ValidationError as exc:
        raise ToolInputRejected(str(exc)) from exc
    allowed = frozenset(profile.allowed_schemas)
    if not set(payload.allowed_schemas) <= allowed:
        raise ToolAuthorizationFailure("allowed_schemas is not a subset of the profile")
    if context.tenant_id != binding.tenant_id or context.analysis_id != binding.analysis_id:
        raise ToolAuthorizationFailure("tenant/analysis context mismatch")
    return inspect_schema_catalog(
        conn,
        profile,
        payload.object_ids,
        tenant_id=binding.tenant_id,
        analysis_id=binding.analysis_id,
        profile_id=payload.profile_id,
        observed_at=observed_at,
    )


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


__all__ = [
    "TOOL_DESCRIPTION",
    "TOOL_DESCRIPTION_HASH",
    "TOOL_NAME",
    "TOOL_OUTPUT_CAP_BYTES",
    "TOOL_RETRYABLE",
    "TOOL_SCOPE",
    "TOOL_TIER",
    "TOOL_TIMEOUT_SECONDS",
    "TOOL_VERSION",
    "Connection",
    "ConnectionFailure",
    "EndpointBlocked",
    "InspectSchemaCatalogInput",
    "InspectorError",
    "QueryTimeout",
    "RoleNotReadOnly",
    "RolePermissionReport",
    "TargetProfile",
    "TlsFailure",
    "ToolAuthorizationFailure",
    "ToolContext",
    "ToolInputRejected",
    "UnsupportedServerVersion",
    "assert_endpoint_allowed",
    "classify_connection_error",
    "connect_target",
    "execute_inspect_schema_catalog",
    "inspect_schema_catalog",
    "load_catalog_templates",
    "verify_role_readonly",
]
