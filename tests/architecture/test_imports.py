import ast
from pathlib import Path

import pytest

FORBIDDEN_ROOTS = {
    "fastapi",
    "starlette",
    "langgraph",
    "mcp",
    "psycopg",
    "psycopg2",
    "sqlalchemy",
}

PACKAGE_ROOT = (
    Path(__file__).resolve().parents[2]
    / "packages"
    / "python"
    / "src"
    / "schemadrift_core"
)


def _python_files() -> list[Path]:
    return sorted(PACKAGE_ROOT.rglob("*.py"))


def _imported_roots(tree: ast.AST) -> set[str]:
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                roots.add(node.module.split(".")[0])
    return roots


def test_domain_package_present() -> None:
    assert PACKAGE_ROOT.is_dir(), f"missing domain package: {PACKAGE_ROOT}"
    assert _python_files(), "domain package contains no Python modules"


@pytest.mark.parametrize("path", _python_files(), ids=lambda p: p.name)
def test_domain_does_not_import_frameworks(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    leaked = _imported_roots(tree) & FORBIDDEN_ROOTS
    assert not leaked, f"{path} imports forbidden framework(s): {sorted(leaked)}"