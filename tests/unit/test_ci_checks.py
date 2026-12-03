import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CI_DIR = REPO_ROOT / "scripts" / "ci"


def _load(name: str) -> ModuleType:
    path = CI_DIR / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"_ci_{name}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(root: Path, relative: str, content: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def test_migrations_accept_benign_tree(tmp_path: Path) -> None:
    checker = _load("check_migrations")
    _write(tmp_path, "db/migrations/0001_init.sql", "CREATE TABLE app.t (id uuid);\n")
    assert checker.check(tmp_path) == []


@pytest.mark.parametrize(
    ("content", "rule"),
    [
        ("EXPLAIN ANALYZE SELECT 1;\n", "MIG007"),
        ("\\i other.sql\n", "MIG004"),
        ("CREATE ROLE bad LOGIN SUPERUSER;\n", "MIG005"),
        ("GRANT UPDATE ON app.audit_events TO bad;\n", "MIG006"),
    ],
)
def test_migrations_reject_forbidden_artifact(tmp_path: Path, content: str, rule: str) -> None:
    checker = _load("check_migrations")
    _write(tmp_path, "db/migrations/0001_bad.sql", content)
    assert any(rule in finding for finding in checker.check(tmp_path))


def test_mig006_allows_approval_transition_column_update(tmp_path: Path) -> None:
    checker = _load("check_migrations")
    _write(
        tmp_path,
        "db/migrations/0001_grant.sql",
        "GRANT UPDATE (decision, decided_by, decided_at) ON app.approvals "
        "TO schemadrift_approval_transition;\n",
    )
    assert checker.check(tmp_path) == []


def test_mig006_rejects_app_update_on_approvals(tmp_path: Path) -> None:
    checker = _load("check_migrations")
    _write(
        tmp_path,
        "db/migrations/0001_bad.sql",
        "GRANT UPDATE (decision) ON app.approvals TO schemadrift_app;\n",
    )
    assert any("MIG006" in finding for finding in checker.check(tmp_path))


def test_migrations_reject_bad_name_gap_and_empty(tmp_path: Path) -> None:
    checker = _load("check_migrations")
    _write(tmp_path, "db/migrations/init.sql", "SELECT 1;\n")
    assert any("MIG001" in f for f in checker.check(tmp_path))

    gap = tmp_path / "gap"
    _write(gap, "db/migrations/0001_a.sql", "SELECT 1;\n")
    _write(gap, "db/migrations/0003_b.sql", "SELECT 1;\n")
    assert any("MIG002" in f for f in checker.check(gap))

    empty = tmp_path / "empty"
    _write(empty, "db/migrations/0001_empty.sql", "")
    assert any("MIG003" in f for f in checker.check(empty))


def test_no_production_write_accepts_benign_tree(tmp_path: Path) -> None:
    checker = _load("check_no_production_write_tools")
    _write(
        tmp_path,
        "apps/sandbox-runner/src/runner.py",
        'plan = "EXPLAIN (FORMAT JSON) SELECT 1"\n',
    )
    _write(
        tmp_path,
        "apps/api/src/schemadrift/main.py",
        "def inspect(profile_id: str) -> None:\n    return None\n",
    )
    assert checker.check(tmp_path) == []


@pytest.mark.parametrize(
    ("content", "rule"),
    [
        ("def prod_write(*args):\n    pass\n", "PWR001"),
        ('sql = "EXPLAIN ANALYZE SELECT 1"\n', "PWR002"),
        ("import os\nos.system('echo hi')\n", "PWR004"),
    ],
)
def test_no_production_write_rejects_forbidden_artifact(
    tmp_path: Path, content: str, rule: str
) -> None:
    checker = _load("check_no_production_write_tools")
    _write(tmp_path, "apps/mcp/src/tools/x.py", content)
    assert any(rule in finding for finding in checker.check(tmp_path))


def test_no_production_write_rejects_raw_sql_execution(tmp_path: Path) -> None:
    checker = _load("check_no_production_write_tools")
    _write(
        tmp_path, "apps/api/src/schemadrift/x.py", "def run(sql: str):\n    cursor.execute(sql)\n"
    )
    assert any("PWR003" in f for f in checker.check(tmp_path))


def _docs_tree(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "README.md",
        "# Demo\n\n"
        "`scripts/ci/check_migrations.py`\n"
        "`scripts/ci/check_no_production_write_tools.py`\n"
        "`scripts/ci/check_docs.py`\n"
        "`001-schema-migration-guardian`\n",
    )
    _write(
        tmp_path,
        "docs/security.md",
        "## 9. Encryption, retention, and deletion\n"
        "Completed analyses retained 90 days, then purged.\n\n"
        "## 10. Audit\n",
    )
    _write(
        tmp_path,
        "docs/adr/0001-retention-approval-notification.md",
        "Retention is 90 days by default.\n",
    )
    _write(tmp_path, "docs/constitution.md", "Production data writes are prohibited.\n")
    _write(tmp_path, "AGENTS.md", "Never add a production write credential.\n")


def test_docs_accept_benign_tree(tmp_path: Path) -> None:
    checker = _load("check_docs")
    _docs_tree(tmp_path)
    assert checker.check(tmp_path) == []


def test_docs_reject_missing_readme_references(tmp_path: Path) -> None:
    checker = _load("check_docs")
    _docs_tree(tmp_path)
    _write(tmp_path, "README.md", "# Demo\n")
    assert any("DOC001" in f for f in checker.check(tmp_path))


def test_docs_reject_retention_mismatch(tmp_path: Path) -> None:
    checker = _load("check_docs")
    _docs_tree(tmp_path)
    _write(
        tmp_path,
        "docs/security.md",
        "## 9. Encryption, retention, and deletion\nOld 30d/180d/1y policy.\n\n## 10. Audit\n",
    )
    findings = checker.check(tmp_path)
    assert any("DOC002" in f for f in findings)
    assert any("DOC003" in f for f in findings)


def test_docs_reject_missing_production_prohibition(tmp_path: Path) -> None:
    checker = _load("check_docs")
    _docs_tree(tmp_path)
    _write(tmp_path, "AGENTS.md", "No policy statement here.\n")
    assert any("DOC004" in f for f in checker.check(tmp_path))
