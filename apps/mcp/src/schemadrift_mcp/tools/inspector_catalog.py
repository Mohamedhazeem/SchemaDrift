from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, ValidationError

from schemadrift_core.domain.evidence import Evidence, EvidenceType, EvidenceValidity
from schemadrift_mcp.auth.scope import ScopeError, require_allowed_identifier
from schemadrift_mcp.tools.inspector_broker import (
    _MAX_MAJOR,
    _MIN_MAJOR,
    Connection,
    ConnectionFailure,
    InspectorError,
    TargetProfile,
    ToolAuthorizationFailure,
    ToolContext,
    ToolInputRejected,
    UnsupportedServerVersion,
    _canonical,
    _run_query,
    classify_connection_error,
)

_DEFAULT_CATALOG_PATH = (
    Path(__file__).resolve().parents[5] / "db" / "query_templates" / "catalog.sql"
)
_MARKER = re.compile(r"(?m)^--\s*name:\s*")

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


class InspectSchemaCatalogInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    profile_id: UUID
    allowed_schemas: tuple[str, ...]
    object_ids: tuple[str, ...]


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
