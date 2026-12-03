from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from schemadrift_core.domain.evidence import EvidenceType, EvidenceValidity
from schemadrift_mcp.auth.scope import ScopeError
from schemadrift_mcp.registry.manifest import compute_description_hash
from schemadrift_mcp.tools.inspector import (
    TOOL_DESCRIPTION,
    TOOL_DESCRIPTION_HASH,
    TOOL_NAME,
    TOOL_OUTPUT_CAP_BYTES,
    TOOL_RETRYABLE,
    TOOL_SCOPE,
    TOOL_TIER,
    TOOL_TIMEOUT_SECONDS,
    TOOL_VERSION,
    ConnectionFailure,
    EndpointBlocked,
    InspectSchemaCatalogInput,
    QueryTimeout,
    RoleNotReadOnly,
    RolePermissionReport,
    TargetProfile,
    ToolAuthorizationFailure,
    ToolContext,
    ToolInputRejected,
    UnsupportedServerVersion,
    assert_endpoint_allowed,
    execute_inspect_schema_catalog,
    inspect_schema_catalog,
    load_catalog_templates,
    verify_role_readonly,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
CATALOG = REPO_ROOT / "db" / "query_templates" / "catalog.sql"

TENANT = UUID("00000000-0000-0000-0000-00000000000a")
ANALYSIS = UUID("00000000-0000-0000-0000-00000000000b")
PROFILE_ID = UUID("00000000-0000-0000-0000-00000000000c")

_SERVER_VERSION = (("18.7", "180007"), [])
_TABLES = (
    None,
    [
        (
            12345,
            "public",
            "orders",
            "r",
            10,
            False,
            False,
            100,
            "8 MB",
        )
    ],
)
_COLUMNS = (
    None,
    [
        (
            "public",
            "orders",
            "id",
            1,
            "bigint",
            True,
            "",
            None,
            "",
        )
    ],
)
_INDEXES = (
    None,
    [
        (
            "public",
            "orders",
            "orders_pkey",
            999,
            "CREATE UNIQUE INDEX orders_pkey ON public.orders USING btree (id)",
            "btree",
            True,
            True,
            True,
            8192,
        )
    ],
)
_CONSTRAINTS = (
    None,
    [
        (
            "public",
            "orders",
            "orders_pkey",
            "p",
            "PRIMARY KEY (id)",
            True,
            None,
            None,
        )
    ],
)


class _FakeCursor:
    def __init__(self, responses: dict[str, Any]) -> None:
        self._responses = responses
        self._rows: list[tuple[Any, ...]] = []
        self._one: tuple[Any, ...] | None = None
        self.closed = False

    def execute(self, query: str, params: tuple[Any, ...] | None = None) -> None:
        del params
        for key, value in self._responses.items():
            if key in query:
                if isinstance(value, Exception):
                    raise value
                self._one = value[0]
                self._rows = list(value[1])
                return
        raise AssertionError(f"unexpected query: {query!r}")

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._one

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._rows)

    def close(self) -> None:
        self.closed = True


class _FakeConnection:
    def __init__(self, responses: dict[str, Any]) -> None:
        self._responses = responses
        self.cursors: list[_FakeCursor] = []

    def cursor(self) -> _FakeCursor:
        cursor = _FakeCursor(self._responses)
        self.cursors.append(cursor)
        return cursor


class _ExplodingConnection:
    def cursor(self) -> Any:
        raise AssertionError("connection must not be used")


def _profile() -> TargetProfile:
    return TargetProfile(
        host="10.0.0.5",
        port=5432,
        dbname="target",
        secret_ref="secret-manager://tenant/target",
        allowed_schemas=("public",),
        server_version="18.7",
    )


def _catalog_connection() -> _FakeConnection:
    return _FakeConnection(
        {
            "current_setting('server_version')": _SERVER_VERSION,
            "relkind IN": _TABLES,
            "pg_attribute": _COLUMNS,
            "pg_index": _INDEXES,
            "pg_constraint": _CONSTRAINTS,
        }
    )


def _context() -> ToolContext:
    return ToolContext(tenant_id=TENANT, analysis_id=ANALYSIS)


def _raw() -> dict[str, object]:
    return {
        "profile_id": str(PROFILE_ID),
        "allowed_schemas": ["public"],
        "object_ids": ["public.orders"],
    }


def test_assert_endpoint_allowed_blocks_loopback() -> None:
    with pytest.raises(EndpointBlocked):
        assert_endpoint_allowed("127.0.0.1", 5432, frozenset())
    with pytest.raises(EndpointBlocked):
        assert_endpoint_allowed("::1", 5432, frozenset())


def test_assert_endpoint_allowed_blocks_link_local_and_metadata() -> None:
    with pytest.raises(EndpointBlocked):
        assert_endpoint_allowed("169.254.169.254", 80, frozenset({"169.254.169.254"}))
    with pytest.raises(EndpointBlocked):
        assert_endpoint_allowed("fe80::1", 5432, frozenset())


def test_assert_endpoint_allowed_blocks_multicast() -> None:
    with pytest.raises(EndpointBlocked):
        assert_endpoint_allowed("224.0.0.1", 5432, frozenset())
    with pytest.raises(EndpointBlocked):
        assert_endpoint_allowed("ff02::1", 5432, frozenset())


def test_assert_endpoint_allowed_blocks_unapproved_rfc1918() -> None:
    with pytest.raises(EndpointBlocked):
        assert_endpoint_allowed("10.0.0.5", 5432, frozenset())
    with pytest.raises(EndpointBlocked):
        assert_endpoint_allowed("192.168.1.10", 5432, frozenset())
    with pytest.raises(EndpointBlocked):
        assert_endpoint_allowed("fd00::1", 5432, frozenset())


def test_assert_endpoint_allowed_allows_public_ip() -> None:
    assert assert_endpoint_allowed("8.8.8.8", 5432, frozenset()) is None


def test_assert_endpoint_allowed_allows_approved_private_ip() -> None:
    assert assert_endpoint_allowed("10.0.0.5", 5432, frozenset({"10.0.0.5"})) is None


def test_assert_endpoint_allowed_rejects_bad_port() -> None:
    with pytest.raises(EndpointBlocked):
        assert_endpoint_allowed("8.8.8.8", 0, frozenset())
    with pytest.raises(EndpointBlocked):
        assert_endpoint_allowed("8.8.8.8", 70000, frozenset())


def test_assert_endpoint_allowed_rejects_hostname() -> None:
    with pytest.raises(EndpointBlocked):
        assert_endpoint_allowed("db.internal", 5432, frozenset())


def test_verify_role_readonly_accepts_readonly_role() -> None:
    conn = _FakeConnection(
        {
            "transaction_read_only": (("on",), []),
            "pg_roles": ((False, False), []),
            "role_table_grants": (None, []),
        }
    )
    report = verify_role_readonly(conn)
    assert isinstance(report, RolePermissionReport)
    assert report.transaction_read_only is True
    assert report.is_superuser is False
    assert report.has_bypassrls is False
    assert report.can_write is False
    assert report.grants == ()


def test_verify_role_readonly_rejects_superuser() -> None:
    conn = _FakeConnection(
        {
            "transaction_read_only": (("on",), []),
            "pg_roles": ((True, False), []),
            "role_table_grants": (None, []),
        }
    )
    with pytest.raises(RoleNotReadOnly):
        verify_role_readonly(conn)


def test_verify_role_readonly_rejects_bypassrls() -> None:
    conn = _FakeConnection(
        {
            "transaction_read_only": (("on",), []),
            "pg_roles": ((False, True), []),
            "role_table_grants": (None, []),
        }
    )
    with pytest.raises(RoleNotReadOnly):
        verify_role_readonly(conn)


def test_verify_role_readonly_rejects_write_grant() -> None:
    conn = _FakeConnection(
        {
            "transaction_read_only": (("on",), []),
            "pg_roles": ((False, False), []),
            "role_table_grants": (None, [("public", "orders", "INSERT")]),
        }
    )
    with pytest.raises(RoleNotReadOnly):
        verify_role_readonly(conn)


def test_verify_role_readonly_rejects_readwrite_session() -> None:
    conn = _FakeConnection(
        {
            "transaction_read_only": (("off",), []),
            "pg_roles": ((False, False), []),
            "role_table_grants": (None, []),
        }
    )
    with pytest.raises(RoleNotReadOnly):
        verify_role_readonly(conn)


def test_load_catalog_templates_parses_markers() -> None:
    templates = load_catalog_templates(CATALOG)
    for required in ("server_version", "tables", "columns", "indexes", "constraints"):
        assert required in templates
        assert templates[required].strip().upper().startswith("SELECT")


def test_inspect_schema_catalog_returns_evidence() -> None:
    observed = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
    evidence = inspect_schema_catalog(
        _catalog_connection(),
        _profile(),
        ("public.orders",),
        tenant_id=TENANT,
        analysis_id=ANALYSIS,
        profile_id=PROFILE_ID,
        observed_at=observed,
    )
    assert len(evidence) == 1
    record = evidence[0]
    assert record.evidence_type == EvidenceType.CATALOG
    assert record.validity == EvidenceValidity.VALID
    assert record.tenant_id == TENANT
    assert record.analysis_id == ANALYSIS
    assert record.observed_at == observed
    assert record.source_version == "18.7"
    assert record.source_ref["schema"] == "public"
    assert record.source_ref["table"] == "orders"
    assert record.source_ref["profile_id"] == str(PROFILE_ID)
    assert record.structured_value["columns"]


def test_inspect_schema_catalog_marks_partial_when_table_missing() -> None:
    conn = _FakeConnection(
        {
            "current_setting('server_version')": _SERVER_VERSION,
            "relkind IN": (None, []),
            "pg_attribute": _COLUMNS,
            "pg_index": _INDEXES,
            "pg_constraint": _CONSTRAINTS,
        }
    )
    evidence = inspect_schema_catalog(
        conn,
        _profile(),
        ("public.orders",),
        tenant_id=TENANT,
        analysis_id=ANALYSIS,
    )
    assert evidence[0].validity == EvidenceValidity.PARTIAL


def test_inspect_schema_catalog_rejects_disallowed_schema() -> None:
    with pytest.raises(ScopeError):
        inspect_schema_catalog(
            _catalog_connection(),
            _profile(),
            ("secret.orders",),
            tenant_id=TENANT,
            analysis_id=ANALYSIS,
        )


def test_inspect_schema_catalog_typed_failure_on_timeout() -> None:
    conn = _FakeConnection({"current_setting('server_version')": TimeoutError("boom")})
    with pytest.raises(QueryTimeout):
        inspect_schema_catalog(
            conn,
            _profile(),
            ("public.orders",),
            tenant_id=TENANT,
            analysis_id=ANALYSIS,
        )


def test_inspect_schema_catalog_rejects_unsupported_version() -> None:
    conn = _FakeConnection(
        {
            "current_setting('server_version')": (("19.0", "190000"), []),
            "relkind IN": _TABLES,
            "pg_attribute": _COLUMNS,
            "pg_index": _INDEXES,
            "pg_constraint": _CONSTRAINTS,
        }
    )
    with pytest.raises(UnsupportedServerVersion):
        inspect_schema_catalog(
            conn,
            _profile(),
            ("public.orders",),
            tenant_id=TENANT,
            analysis_id=ANALYSIS,
        )


def test_tool_input_forbids_extra_fields() -> None:
    with pytest.raises(ValidationError):
        InspectSchemaCatalogInput.model_validate({**_raw(), "sql": "DROP TABLE orders"})


@pytest.mark.parametrize("field", ["sql", "ddl", "function", "write", "query_text"])
def test_tool_input_rejects_raw_sql_like_args(field: str) -> None:
    with pytest.raises(ValidationError):
        InspectSchemaCatalogInput.model_validate({**_raw(), field: "DROP TABLE orders"})


def test_tool_metadata_is_pinned() -> None:
    assert TOOL_NAME == "inspect_schema_catalog"
    assert TOOL_VERSION == "1.0.0"
    assert TOOL_TIER == 1
    assert TOOL_SCOPE == "catalog:read"
    assert TOOL_RETRYABLE == "transient"
    assert TOOL_TIMEOUT_SECONDS > 0
    assert TOOL_OUTPUT_CAP_BYTES > 0
    assert compute_description_hash(TOOL_DESCRIPTION) == TOOL_DESCRIPTION_HASH


def test_execute_rejects_raw_sql_before_connect() -> None:
    with pytest.raises(ToolInputRejected):
        execute_inspect_schema_catalog(
            _ExplodingConnection(),
            _profile(),
            {**_raw(), "sql": "DROP TABLE orders"},
            _context(),
            _context(),
        )


def test_execute_tenant_mismatch_fails_closed() -> None:
    other = ToolContext(
        tenant_id=UUID("00000000-0000-0000-0000-0000000000ff"),
        analysis_id=ANALYSIS,
    )
    with pytest.raises(ToolAuthorizationFailure):
        execute_inspect_schema_catalog(
            _ExplodingConnection(), _profile(), _raw(), other, _context()
        )


def test_execute_analysis_mismatch_fails_closed() -> None:
    other = ToolContext(
        tenant_id=TENANT,
        analysis_id=UUID("00000000-0000-0000-0000-0000000000ff"),
    )
    with pytest.raises(ToolAuthorizationFailure):
        execute_inspect_schema_catalog(
            _ExplodingConnection(), _profile(), _raw(), _context(), other
        )


def test_execute_subset_schema_not_in_profile_fails_closed() -> None:
    raw = {**_raw(), "allowed_schemas": ["other"]}
    with pytest.raises(ToolAuthorizationFailure):
        execute_inspect_schema_catalog(
            _ExplodingConnection(), _profile(), raw, _context(), _context()
        )


def test_execute_valid_call_returns_evidence() -> None:
    evidence = execute_inspect_schema_catalog(
        _catalog_connection(),
        _profile(),
        _raw(),
        _context(),
        _context(),
        observed_at=datetime(2026, 12, 2, 12, 0, tzinfo=UTC),
    )
    assert len(evidence) == 1
    assert evidence[0].evidence_type == EvidenceType.CATALOG
    assert evidence[0].source_version == "18.7"
    assert evidence[0].observed_at == datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


def test_connection_failure_is_typed() -> None:
    conn = _FakeConnection({"current_setting('server_version')": ConnectionFailure("down")})
    with pytest.raises(ConnectionFailure):
        inspect_schema_catalog(
            conn,
            _profile(),
            ("public.orders",),
            tenant_id=TENANT,
            analysis_id=ANALYSIS,
        )
