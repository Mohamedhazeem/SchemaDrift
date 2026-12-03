import configparser
import tomllib
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
PYPROJECT = REPO_ROOT / "pyproject.toml"
ALEMBIC_INI = REPO_ROOT / "alembic.ini"
ENV_PY = REPO_ROOT / "db" / "migrations" / "env.py"
ADR_DIR = REPO_ROOT / "docs" / "adr"

BASELINE_DEPENDENCIES = {
    "fastapi==0.163.1",
    "pydantic==2.14.4",
    "langgraph==1.2.24",
    "mcp==2.3.0",
    "psycopg[binary]==3.3.9",
}
APPROVED_DEPENDENCIES = {
    "alembic==1.20.1",
    "pyjwt[crypto]==2.15.1",
    "langgraph-checkpoint-postgres==3.2.1",
}


def _dependencies() -> set[str]:
    with PYPROJECT.open("rb") as handle:
        project = tomllib.load(handle)["project"]
    return set(project["dependencies"])


def test_approved_dependencies_are_exact_direct_pins() -> None:
    assert _dependencies() == BASELINE_DEPENDENCIES | APPROVED_DEPENDENCIES


@pytest.mark.parametrize(
    ("package", "pin"),
    [
        ("alembic", "alembic==1.20.1"),
        ("pyjwt", "pyjwt[crypto]==2.15.1"),
        ("langgraph-checkpoint-postgres", "langgraph-checkpoint-postgres==3.2.1"),
    ],
)
def test_each_approved_package_has_one_exact_pin(package: str, pin: str) -> None:
    matches = [dependency for dependency in _dependencies() if dependency.startswith(package)]
    assert matches == [pin]
    assert ">=" not in pin and "<" not in pin and "~=" not in pin


@pytest.mark.parametrize(
    ("filename", "required_text"),
    [
        (
            "0003-phase2-dependencies.md",
            ("alembic==1.20.1", "pyjwt[crypto]==2.15.1", "langgraph-checkpoint-postgres==3.2.1"),
        ),
        (
            "0004-tier0-additive-assets.md",
            ("tests/security/test_isolation.py", "scripts/ci/gen_contracts.py"),
        ),
    ],
)
def test_adr_exists_with_approval_record(filename: str, required_text: tuple[str, ...]) -> None:
    path = ADR_DIR / filename
    assert path.is_file()
    content = path.read_text(encoding="utf-8")
    assert "## Approval record" in content
    assert "**Human approver:**" in content
    assert "**Approval date:** 2026-12-02" in content
    assert "**Status:** Accepted" in content
    for text in required_text:
        assert text in content


def test_alembic_uses_fixed_reviewed_sql_directory() -> None:
    config = configparser.ConfigParser()
    config.read(ALEMBIC_INI, encoding="utf-8")
    assert config["alembic"]["script_location"] == "db/migrations"
    assert not config["alembic"].get("sqlalchemy.url", "").strip()

    source = ENV_PY.read_text(encoding="utf-8")
    assert "REVIEWED_SQL_DIRECTORY = Path(__file__).resolve().parent" in source
    assert 'REVIEWED_SQL_DIRECTORY.glob("*.sql")' in source
    assert "SQL_FILE_NAME.fullmatch(path.name)" in source
    assert 'op.execute(path.read_text(encoding="utf-8"))' in source
    assert 'DATABASE_URL_ENV = "DATABASE_URL"' in source
    assert source.count("os.environ") == 1
    assert "MIGRATIONS_DIR" not in source


def test_alembic_environment_has_no_arbitrary_execution_primitive() -> None:
    source = ENV_PY.read_text(encoding="utf-8")
    assert "subprocess" not in source
    assert "os.system" not in source
    assert "EXPLAIN ANALYZE" not in source
