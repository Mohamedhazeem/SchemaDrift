"""Static, database-free proof that the membership resolver is minimal (T056).

Parses the reviewed migration text with the same regex approach as
tests/unit/test_migrations.py and asserts the resolver capability role owns one
fixed SECURITY DEFINER function, holds SELECT only on the three identity tables,
and retains no role membership or temporary grant after RESET ROLE
(architecture.md section 5.7, SC-004).
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
MIGRATION_DIR = REPO_ROOT / "db" / "migrations"
RESOLVER_MIGRATION = MIGRATION_DIR / "0003_membership_resolver.sql"

RESOLVER_ROLE = "schemadrift_membership_resolver"
MIGRATOR_ROLE = "schemadrift_migrator"
APP_ROLE = "schemadrift_app"
IDENTITY_TABLES = {"tenants", "users", "tenant_memberships"}
WRITE_PRIVILEGES = r"\b(UPDATE|DELETE|TRUNCATE|INSERT)\b"

LINE_COMMENT = re.compile(r"--[^\n]*")
BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)


def _clean(text: str) -> str:
    return LINE_COMMENT.sub("", BLOCK_COMMENT.sub("", text))


def _resolver_sql() -> str:
    return _clean(RESOLVER_MIGRATION.read_text(encoding="utf-8"))


def _all_sql() -> str:
    return "\n".join(
        _clean(path.read_text(encoding="utf-8")) for path in sorted(MIGRATION_DIR.glob("*.sql"))
    )


def _resolver_attributes() -> str:
    roles = re.findall(
        rf"CREATE\s+ROLE\s+{RESOLVER_ROLE}\b([^;]*)",
        _all_sql(),
        re.IGNORECASE,
    )
    assert len(roles) == 1
    return roles[0]


def test_resolver_role_is_nologin_and_bypassrls_only() -> None:
    attributes = _resolver_attributes()
    tokens = set(re.findall(r"\b[A-Z]+\b", attributes))
    assert tokens == {
        "NOLOGIN",
        "NOSUPERUSER",
        "NOCREATEDB",
        "NOCREATEROLE",
        "NOINHERIT",
        "BYPASSRLS",
    }
    assert re.search(r"\bNOLOGIN\b", attributes)
    assert re.search(r"\bBYPASSRLS\b", attributes)
    assert not re.search(r"\bLOGIN\b", attributes)
    assert not re.search(r"\bSUPERUSER\b", attributes)
    assert not re.search(r"\bCREATEDB\b", attributes)
    assert not re.search(r"\bCREATEROLE\b", attributes)


def test_resolver_owns_exactly_one_function() -> None:
    text = _resolver_sql()
    definitions = re.findall(r"CREATE\s+FUNCTION\s+app\.(\w+)", text, re.IGNORECASE)
    assert definitions == ["resolve_active_membership"]
    assert set(definitions) == {"resolve_active_membership"}


def test_resolver_has_select_only_grants_on_identity_tables() -> None:
    text = _resolver_sql()
    grants = [
        statement.strip()
        for statement in text.split(";")
        if re.match(r"\s*GRANT\b", statement, re.IGNORECASE)
        and re.search(r"\bON\s+app\.", statement, re.IGNORECASE)
        and not re.search(r"\bON\s+(?:FUNCTION|SCHEMA)\b", statement, re.IGNORECASE)
    ]
    assert len(grants) == 1
    grant = grants[0]
    assert re.search(rf"\bTO\s+{RESOLVER_ROLE}\b", grant, re.IGNORECASE)
    assert re.search(r"\bSELECT\b", grant, re.IGNORECASE)
    assert not re.search(WRITE_PRIVILEGES, grant, re.IGNORECASE)
    assert set(re.findall(r"app\.(\w+)", grant)) == IDENTITY_TABLES


def test_execute_revoked_from_public_and_granted_to_app() -> None:
    text = _resolver_sql()
    assert re.search(
        r"REVOKE\s+ALL\s+ON\s+FUNCTION\s+app\.resolve_active_membership\b"
        r".*?\bFROM\s+PUBLIC\b",
        text,
        re.IGNORECASE | re.DOTALL,
    )
    assert re.search(
        rf"GRANT\s+EXECUTE\s+ON\s+FUNCTION\s+app\.resolve_active_membership\b"
        rf".*?\bTO\s+{APP_ROLE}\b",
        text,
        re.IGNORECASE | re.DOTALL,
    )


def test_temporary_grants_are_present_and_revoked() -> None:
    text = _resolver_sql()
    assert re.search(
        rf"GRANT\s+CREATE\s+ON\s+SCHEMA\s+app\s+TO\s+{RESOLVER_ROLE}\b",
        text,
        re.IGNORECASE,
    )
    assert re.search(
        rf"GRANT\s+{RESOLVER_ROLE}\s+TO\s+{MIGRATOR_ROLE}\b",
        text,
        re.IGNORECASE,
    )
    assert re.search(
        rf"REVOKE\s+CREATE\s+ON\s+SCHEMA\s+app\s+FROM\s+{RESOLVER_ROLE}\b",
        text,
        re.IGNORECASE,
    )
    assert re.search(
        rf"REVOKE\s+{RESOLVER_ROLE}\s+FROM\s+{MIGRATOR_ROLE}\b",
        text,
        re.IGNORECASE,
    )


def test_no_surviving_role_membership_after_reset_role() -> None:
    text = _resolver_sql()
    parts = re.split(r"\bRESET\s+ROLE\b", text, maxsplit=1, flags=re.IGNORECASE)
    assert len(parts) == 2
    before, after = parts
    assert re.search(
        rf"\bGRANT\s+{RESOLVER_ROLE}\s+TO\s+{MIGRATOR_ROLE}\b",
        before,
        re.IGNORECASE,
    )
    assert not re.search(rf"\bGRANT\b\s+{RESOLVER_ROLE}\b", after, re.IGNORECASE)
    assert not re.search(rf"\bGRANT\b[^;]*\bTO\s+{RESOLVER_ROLE}\b", after, re.IGNORECASE)
    assert re.search(rf"\bREVOKE\s+{RESOLVER_ROLE}\s+FROM\b", after, re.IGNORECASE)


def test_function_is_security_definer_stable_with_pinned_search_path() -> None:
    text = _resolver_sql()
    function = re.search(
        r"CREATE\s+FUNCTION\s+app\.resolve_active_membership(.*?)\$function\$;",
        text,
        re.IGNORECASE | re.DOTALL,
    )
    assert function is not None
    body = function.group(1)
    assert re.search(r"\bSECURITY\s+DEFINER\b", body, re.IGNORECASE)
    assert re.search(r"\bSTABLE\b", body, re.IGNORECASE)
    assert re.search(r"\bSET\s+search_path\s*=\s*pg_catalog\s*,\s*app\b", body, re.IGNORECASE)
