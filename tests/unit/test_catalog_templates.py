import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CATALOG = REPO_ROOT / "db" / "query_templates" / "catalog.sql"

MARKER = re.compile(r"(?m)^--\s*name:\s*")
FORBIDDEN = re.compile(
    r"\b(?:INSERT|UPDATE|DELETE|DDL|COPY|CALL|DO)\b|\bEXPLAIN\s+ANALYZE\b",
    re.IGNORECASE,
)


def _read() -> str:
    return CATALOG.read_text(encoding="utf-8")


def _templates(text: str) -> dict[str, str]:
    parts = MARKER.split(text)
    templates: dict[str, str] = {}
    for part in parts[1:]:
        lines = part.splitlines()
        name = lines[0].strip()
        body = "\n".join(lines[1:]).strip()
        templates[name] = body
    return templates


def test_catalog_file_exists() -> None:
    assert CATALOG.is_file()


def test_has_at_least_four_templates() -> None:
    templates = _templates(_read())
    assert len(templates) >= 4
    for required in ("tables", "columns", "indexes", "constraints"):
        assert required in templates


def test_server_version_template_exists() -> None:
    templates = _templates(_read())
    assert "server_version" in templates
    assert templates["server_version"].strip().upper().startswith("SELECT")


def test_every_statement_is_a_select() -> None:
    templates = _templates(_read())
    assert templates
    for name, body in templates.items():
        assert body.strip().upper().startswith("SELECT"), name


def test_no_forbidden_tokens() -> None:
    match = FORBIDDEN.search(_read())
    assert match is None, match.group(0) if match else ""


def test_placeholders_are_only_percent_s() -> None:
    text = _read()
    assert "{" not in text
    assert "}" not in text
    assert ".format(" not in text
    assert "; drop" not in text.lower()
    for match in re.finditer(r"%", text):
        assert text[match.end() : match.end() + 1] == "s"
