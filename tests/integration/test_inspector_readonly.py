from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from schemadrift_mcp.auth.scope import ScopeError, require_allowed_identifier
from schemadrift_mcp.registry.manifest import load_and_verify
from schemadrift_mcp.tools.inspector import (
    EndpointBlocked,
    RoleNotReadOnly,
    RolePermissionReport,
    TargetProfile,
    assert_endpoint_allowed,
    inspect_schema_catalog,
    verify_role_readonly,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
MANIFEST_PATH = (
    REPO_ROOT / "apps" / "mcp" / "src" / "schemadrift_mcp" / "registry" / "manifest.json"
)

TENANT = UUID("00000000-0000-0000-0000-00000000000a")
ANALYSIS = UUID("00000000-0000-0000-0000-00000000000b")

_TEMPLATES = {
    "server_version": "SELECT 1",
    "tables": "SELECT 1",
    "columns": "SELECT 1",
    "indexes": "SELECT 1",
    "constraints": "SELECT 1",
}

_INJECTION_PAYLOADS = ["'; DROP TABLE", "a.b", 'a"b', ""]


def _profile() -> TargetProfile:
    return TargetProfile(
        host="10.0.0.5",
        port=5432,
        dbname="target",
        secret_ref="secret-manager://tenant/target",
        allowed_schemas=("public",),
        server_version="18.7",
    )


class _FakeCursor:
    def __init__(self, responses: dict[str, Any]) -> None:
        self._responses = responses
        self._one: tuple[Any, ...] | None = None
        self._rows: list[tuple[Any, ...]] = []
        self.closed = False

    def execute(self, query: str, params: tuple[Any, ...] | None = None) -> None:
        del params
        for key, value in self._responses.items():
            if key in query:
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
        self._cursor = _FakeCursor(responses)

    def cursor(self) -> _FakeCursor:
        return self._cursor


class _ExplodingConnection:
    def cursor(self) -> Any:
        raise AssertionError("connection must not be used")


def _readonly_connection() -> _FakeConnection:
    return _FakeConnection(
        {
            "transaction_read_only": (("on",), []),
            "pg_roles": ((False, False), []),
            "role_table_grants": (None, []),
        }
    )


def test_verify_role_readonly_accepts_readonly_role() -> None:
    report = verify_role_readonly(_readonly_connection())

    assert isinstance(report, RolePermissionReport)
    assert report.transaction_read_only is True
    assert report.can_write is False
    assert report.is_superuser is False
    assert report.has_bypassrls is False
    assert report.grants == ()


@pytest.mark.parametrize(
    "responses",
    [
        {
            "transaction_read_only": (("on",), []),
            "pg_roles": ((True, False), []),
            "role_table_grants": (None, []),
        },
        {
            "transaction_read_only": (("on",), []),
            "pg_roles": ((False, True), []),
            "role_table_grants": (None, []),
        },
        {
            "transaction_read_only": (("on",), []),
            "pg_roles": ((False, False), []),
            "role_table_grants": (None, [("public", "orders", "INSERT")]),
        },
        {
            "transaction_read_only": (("off",), []),
            "pg_roles": ((False, False), []),
            "role_table_grants": (None, []),
        },
    ],
    ids=["superuser", "bypassrls", "write_grant", "readwrite_session"],
)
def test_verify_role_readonly_rejects_privileged_roles(responses: dict[str, Any]) -> None:
    with pytest.raises(RoleNotReadOnly):
        verify_role_readonly(_FakeConnection(responses))


@pytest.mark.parametrize("payload", _INJECTION_PAYLOADS)
def test_require_allowed_identifier_rejects_injection_payloads(payload: str) -> None:
    with pytest.raises(ScopeError):
        require_allowed_identifier(payload, frozenset({"orders"}), "relation")


@pytest.mark.parametrize("payload", _INJECTION_PAYLOADS)
def test_injection_payload_rejected_before_cursor_use(payload: str) -> None:
    with pytest.raises(ScopeError):
        inspect_schema_catalog(
            _ExplodingConnection(),
            _profile(),
            (payload,),
            tenant_id=TENANT,
            analysis_id=ANALYSIS,
            templates=_TEMPLATES,
        )


@pytest.mark.parametrize("host", ["127.0.0.1", "::1"])
def test_endpoint_blocks_loopback(host: str) -> None:
    with pytest.raises(EndpointBlocked):
        assert_endpoint_allowed(host, 5432, frozenset())


@pytest.mark.parametrize("host", ["169.254.169.254", "fe80::1"])
def test_endpoint_blocks_link_local_and_metadata(host: str) -> None:
    with pytest.raises(EndpointBlocked):
        assert_endpoint_allowed(host, 5432, frozenset({"169.254.169.254"}))


@pytest.mark.parametrize("host", ["224.0.0.1", "ff02::1"])
def test_endpoint_blocks_multicast(host: str) -> None:
    with pytest.raises(EndpointBlocked):
        assert_endpoint_allowed(host, 5432, frozenset())


@pytest.mark.parametrize("host", ["10.0.0.5", "192.168.1.10", "fd00::1"])
def test_endpoint_blocks_unapproved_private_ranges(host: str) -> None:
    with pytest.raises(EndpointBlocked):
        assert_endpoint_allowed(host, 5432, frozenset())


def test_endpoint_allows_allowlisted_private_endpoint() -> None:
    assert assert_endpoint_allowed("10.0.0.5", 5432, frozenset({"10.0.0.5"})) is None


def test_manifest_registers_readonly_tools() -> None:
    manifest = load_and_verify(MANIFEST_PATH)
    by_name = {entry.name: entry for entry in manifest.entries}

    assert {
        "inspect_schema_catalog",
        "inspect_query_statistics",
        "inspect_activity_snapshot",
    } <= set(by_name)
    assert by_name["inspect_schema_catalog"].tier == 1
    assert by_name["inspect_query_statistics"].tier == 1
    assert by_name["inspect_activity_snapshot"].tier == 1
