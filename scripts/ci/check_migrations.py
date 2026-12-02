"""Deterministic static policy checks for db/migrations/*.sql."""

from __future__ import annotations

import re
import sys
from pathlib import Path

NUMERIC_PREFIX = re.compile(r"^(\d+)_")
PSQL_META = re.compile(r"^\s*\\")
EXPLAIN_ANALYZE = re.compile(r"\bEXPLAIN\s+ANALYZE\b", re.IGNORECASE)
CREATE_ROLE = re.compile(r"\bCREATE\s+ROLE\b", re.IGNORECASE)
LOGIN = re.compile(r"\bLOGIN\b", re.IGNORECASE)
PRIVILEGED_ATTRIBUTE = re.compile(r"\b(SUPERUSER|BYPASSRLS|CREATEDB|CREATEROLE)\b", re.IGNORECASE)
GRANT = re.compile(r"\bGRANT\b", re.IGNORECASE)
WRITE_PRIVILEGE = re.compile(r"\b(UPDATE|DELETE|TRUNCATE|ALL)\b", re.IGNORECASE)
AUDIT_TABLE = re.compile(r"\b\w*(audit|approval)\w*\b", re.IGNORECASE)
APPROVAL_TRANSITION_UPDATE = re.compile(
    r"GRANT\s+UPDATE\s*\(\s*[^()]*?\S\s*\)\s+ON\s+app\.approvals\s+TO\s+schemadrift_approval_transition",
    re.IGNORECASE,
)
LINE_COMMENT = re.compile(r"--[^\n]*")
BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)


def _strip_comments(text: str) -> str:
    return LINE_COMMENT.sub("", BLOCK_COMMENT.sub("", text))


def _relative(root: Path, path: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def _line_of(text: str, needle: str) -> int:
    offset = text.find(needle)
    return text.count("\n", 0, offset) + 1 if offset >= 0 else 1


def _is_approval_transition_update(statement: str) -> bool:
    """Allow only GRANT UPDATE (<cols>) ON app.approvals TO schemadrift_approval_transition."""
    normalized = " ".join(statement.split())
    match = APPROVAL_TRANSITION_UPDATE.fullmatch(normalized)
    return match is not None


def check(root: Path) -> list[str]:
    directory = root / "db" / "migrations"
    files = sorted(directory.glob("*.sql")) if directory.is_dir() else []
    findings: list[str] = []
    prefixes: list[int] = []

    for path in files:
        rel = _relative(root, path)
        match = NUMERIC_PREFIX.match(path.name)
        if match:
            prefixes.append(int(match.group(1)))
        else:
            findings.append(f"MIG001 {rel}: filename must start with <number>_")

        raw = path.read_text(encoding="utf-8", errors="replace")
        if not raw.strip():
            findings.append(f"MIG003 {rel}: migration file is empty")
        text = _strip_comments(raw)

        for lineno, line in enumerate(text.splitlines(), start=1):
            if PSQL_META.match(line):
                findings.append(f"MIG004 {rel}:{lineno} psql meta-command is not allowed")
        if EXPLAIN_ANALYZE.search(text):
            findings.append(
                f"MIG007 {rel}:{_line_of(text, 'EXPLAIN')} EXPLAIN ANALYZE is forbidden"
            )

        for statement in text.split(";"):
            stripped = statement.strip()
            if not stripped:
                continue
            marker = _line_of(text, stripped[:30])
            if (
                CREATE_ROLE.search(statement)
                and LOGIN.search(statement)
                and PRIVILEGED_ATTRIBUTE.search(statement)
            ):
                findings.append(f"MIG005 {rel}:{marker} privileged LOGIN role is forbidden")
            if (
                GRANT.search(statement)
                and WRITE_PRIVILEGE.search(statement)
                and AUDIT_TABLE.search(statement)
                and not _is_approval_transition_update(statement)
            ):
                findings.append(f"MIG006 {rel}:{marker} write GRANT on audit table is forbidden")

    ordered = sorted(prefixes)
    if len(set(ordered)) != len(ordered):
        findings.append("MIG002 duplicate migration numeric prefix")
    elif ordered and ordered != list(range(1, len(ordered) + 1)):
        findings.append("MIG002 migration numeric prefixes must be contiguous from 1")
    return findings


def main(argv: list[str] | None = None) -> int:
    root = Path(argv[1]) if argv and len(argv) > 1 else Path(__file__).resolve().parents[2]
    findings = check(root)
    for finding in findings:
        print(finding)
    if findings:
        print(f"FAIL: {len(findings)} migration policy violation(s)", file=sys.stderr)
        return 1
    print("OK: migration static checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
