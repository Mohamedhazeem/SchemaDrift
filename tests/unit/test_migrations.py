"""Static, database-free policy tests for the reviewed migration baseline."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
MIGRATION_DIR = REPO_ROOT / "db" / "migrations"
ENV_PY = MIGRATION_DIR / "env.py"
CI_DIR = REPO_ROOT / "scripts" / "ci"

EXPECTED_FILES = (
    "0001_roles.sql",
    "0002_identity.sql",
    "0003_membership_resolver.sql",
    "0004_checkpoints.sql",
    "0005_projects_snapshots.sql",
    "0006_analysis.sql",
    "0007_proposals_approvals.sql",
    "0008_tool_audit.sql",
    "0009_rls_policies.sql",
    "0010_approval_functions.sql",
    "0011_analysis_version_binding.sql",
    "0012_sandbox_role.sql",
    "0013_retention.sql",
    "0014_finding_evidence_ext.sql",
    "0015_replay_jti.sql",
)

TENANT_TABLES = (
    "tenant_memberships",
    "projects",
    "database_connection_profiles",
    "repository_snapshots",
    "repository_files",
    "repository_symbols",
    "runbook_documents",
    "runbook_passages",
    "analysis_runs",
    "analysis_artifacts",
    "evidence",
    "findings",
    "finding_evidence",
    "sandbox_runs",
    "migration_proposals",
    "approvals",
    "tool_invocations",
    "audit_events",
    "retention_rows",
    "legal_holds",
    "data_exports",
)

CHECKPOINT_TABLES = ("checkpoints", "checkpoint_blobs", "checkpoint_writes")
WRITE_PRIVILEGES = r"\b(UPDATE|DELETE|TRUNCATE)\b"
LINE_COMMENT = re.compile(r"--[^\n]*")
BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)


def _sql_files() -> dict[str, str]:
    return {
        path.name: path.read_text(encoding="utf-8") for path in sorted(MIGRATION_DIR.glob("*.sql"))
    }


def _clean(text: str) -> str:
    return LINE_COMMENT.sub("", BLOCK_COMMENT.sub("", text))


def _all_sql() -> str:
    return "\n".join(_clean(text) for text in _sql_files().values())


def test_expected_migration_files_exist() -> None:
    files = _sql_files()
    assert set(files) == set(EXPECTED_FILES)
    assert all(text.strip() for text in files.values())


def test_alembic_filename_allowlist_accepts_every_file() -> None:
    source = ENV_PY.read_text(encoding="utf-8")
    match = re.search(r'SQL_FILE_NAME\s*=\s*re\.compile\(r"([^"]+)"\)', source)
    assert match is not None
    allowlist = re.compile(match.group(1))
    files = _sql_files()
    assert files
    for name in files:
        assert allowlist.fullmatch(name), name


def test_no_explain_analyze_or_psql_meta_commands() -> None:
    text = _all_sql()
    assert text
    assert not re.search(r"\bEXPLAIN\s+ANALYZE\b", text, re.IGNORECASE)
    assert [line for line in text.splitlines() if re.match(r"^\s*\\", line)] == []


def test_no_credentials_or_dsn_literals() -> None:
    for name, text in _sql_files().items():
        assert not re.search(r"(?:postgres(?:ql)?|jdbc):\/\/", text, re.IGNORECASE), name
        assert not re.search(r"\b(PASSWORD|SECRET|TOKEN)\s*[:=]\s*'", text, re.IGNORECASE), name


def test_every_tenant_table_has_enable_force_and_one_unique_policy() -> None:
    text = _all_sql()
    enabled = set(
        re.findall(
            r"ALTER\s+TABLE\s+app\.(\w+)\s+ENABLE\s+ROW\s+LEVEL\s+SECURITY", text, re.IGNORECASE
        )
    )
    forced = set(
        re.findall(
            r"ALTER\s+TABLE\s+app\.(\w+)\s+FORCE\s+ROW\s+LEVEL\s+SECURITY", text, re.IGNORECASE
        )
    )
    policies = re.findall(r"CREATE\s+POLICY\s+(\w+)\s+ON\s+app\.(\w+)", text, re.IGNORECASE)
    assert enabled == set(TENANT_TABLES)
    assert forced == set(TENANT_TABLES)
    assert len(policies) == len(TENANT_TABLES)
    assert len({name for name, _ in policies}) == len(policies)
    for table in TENANT_TABLES:
        assert [name for name, target in policies if target == table] == [
            f"{table}_tenant_isolation"
        ]


@pytest.mark.parametrize("table", CHECKPOINT_TABLES)
def test_checkpoint_tables_are_tenant_scoped_by_thread_prefix(table: str) -> None:
    text = _all_sql()
    qualified = rf"agent_state\.{table}"
    assert re.search(
        rf"ALTER\s+TABLE\s+{qualified}\s+ENABLE\s+ROW\s+LEVEL\s+SECURITY", text, re.IGNORECASE
    )
    assert re.search(
        rf"ALTER\s+TABLE\s+{qualified}\s+FORCE\s+ROW\s+LEVEL\s+SECURITY", text, re.IGNORECASE
    )
    policy = re.search(
        rf"CREATE\s+POLICY\s+{table}_tenant_isolation\s+ON\s+{qualified}(.*?);",
        text,
        re.IGNORECASE | re.DOTALL,
    )
    assert policy is not None
    assert "split_part(thread_id, ':', 1)" in policy.group(1)


def test_all_tenant_foreign_keys_are_composite() -> None:
    text = _all_sql()
    composite = re.compile(
        r"FOREIGN\s+KEY\s*\(([^)]*)\)\s*REFERENCES\s+app\.(\w+)\s*\(([^)]*)\)",
        re.IGNORECASE,
    )
    checked = 0
    for local, target, referenced in composite.findall(text):
        if target not in TENANT_TABLES:
            continue
        checked += 1
        local_columns = [column.strip() for column in local.split(",")]
        referenced_columns = [column.strip() for column in referenced.split(",")]
        referenced_pk = "user_id" if target == "tenant_memberships" else "id"
        assert local_columns[0] == "tenant_id", (target, local_columns)
        assert len(local_columns) >= 2, (target, local_columns)
        assert referenced_columns[:2] == ["tenant_id", referenced_pk], (
            target,
            referenced_columns,
        )
    assert checked >= 25


def test_exactly_one_bypassrls_role_exists_and_is_nologin() -> None:
    roles = re.findall(r"CREATE\s+ROLE\s+(\w+)([^;]*)", _all_sql(), re.IGNORECASE)
    bypass = [
        (name, attributes)
        for name, attributes in roles
        if re.search(r"\bBYPASSRLS\b", attributes, re.IGNORECASE)
    ]
    assert len(bypass) == 1
    name, attributes = bypass[0]
    assert name == "schemadrift_membership_resolver"
    assert re.search(r"\bNOLOGIN\b", attributes, re.IGNORECASE)
    assert not re.search(r"\bLOGIN\b", attributes.replace("NOLOGIN", ""), re.IGNORECASE)
    for required in ("NOSUPERUSER", "NOCREATEDB", "NOCREATEROLE", "NOINHERIT"):
        assert required in attributes


def test_resolver_owns_one_function_with_minimal_select_grants() -> None:
    text = _clean(_sql_files()["0003_membership_resolver.sql"])
    definitions = re.findall(r"CREATE\s+FUNCTION\s+app\.(\w+)", text, re.IGNORECASE)
    assert definitions == ["resolve_active_membership"]
    function = re.search(
        r"CREATE\s+FUNCTION\s+app\.resolve_active_membership(.*?)\$function\$;",
        text,
        re.IGNORECASE | re.DOTALL,
    )
    assert function is not None
    for clause in ("SECURITY DEFINER", "STABLE", "SET search_path = pg_catalog, app"):
        assert clause in function.group(1)
    grants = [
        statement.strip()
        for statement in text.split(";")
        if re.match(r"\s*GRANT\b", statement, re.IGNORECASE)
        and re.search(r"\bON\s+app\.", statement, re.IGNORECASE)
        and not re.search(r"\bON\s+FUNCTION\b", statement, re.IGNORECASE)
    ]
    assert len(grants) == 1
    assert re.search(r"\bSELECT\b", grants[0], re.IGNORECASE)
    assert not re.search(WRITE_PRIVILEGES, grants[0], re.IGNORECASE)
    assert set(re.findall(r"app\.(\w+)", grants[0])) == {
        "tenants",
        "users",
        "tenant_memberships",
    }
    assert re.search(
        r"REVOKE\s+ALL\s+ON\s+FUNCTION\s+app\.resolve_active_membership.*FROM\s+PUBLIC",
        text,
        re.IGNORECASE | re.DOTALL,
    )
    assert re.search(
        r"GRANT\s+EXECUTE\s+ON\s+FUNCTION\s+app\.resolve_active_membership",
        text,
        re.IGNORECASE,
    )


def test_app_role_has_no_write_privilege_on_audit_or_approval_tables() -> None:
    app_grants = [
        statement
        for statement in _all_sql().split(";")
        if re.match(r"\s*GRANT\b", statement, re.IGNORECASE)
        and re.search(r"\bschemadrift_app\b", statement, re.IGNORECASE)
    ]
    audited = [
        statement
        for statement in app_grants
        if re.search(r"app\.(audit_events|approvals)\b", statement, re.IGNORECASE)
    ]
    assert audited
    for statement in audited:
        assert not re.search(WRITE_PRIVILEGES, statement, re.IGNORECASE), statement


def _load_checker(name: str) -> ModuleType:
    path = CI_DIR / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"_ci_{name}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_mig006_approval_transition_grant_accepted_but_app_update_rejected(
    tmp_path: Path,
) -> None:
    checker = _load_checker("check_migrations")

    allowed = tmp_path / "allowed"
    (allowed / "db" / "migrations").mkdir(parents=True)
    (allowed / "db" / "migrations" / "0001_grant.sql").write_text(
        "GRANT UPDATE (decision, decided_by, decided_at, execution_status, "
        "execution_attempts, execution_lease_expires_at, execution_started_at, "
        "execution_completed_at, last_error_code, external_resource_id, "
        "external_resource_url, external_result) ON app.approvals "
        "TO schemadrift_approval_transition;\n",
        encoding="utf-8",
    )
    assert checker.check(allowed) == []

    rejected = tmp_path / "rejected"
    (rejected / "db" / "migrations").mkdir(parents=True)
    (rejected / "db" / "migrations" / "0001_bad.sql").write_text(
        "GRANT UPDATE ON app.approvals TO schemadrift_app;\n",
        encoding="utf-8",
    )
    assert any("MIG006" in finding for finding in checker.check(rejected))
