"""Minimal deterministic documentation consistency checks."""

from __future__ import annotations

import re
import sys
from pathlib import Path

CHECK_SCRIPTS = (
    "check_migrations.py",
    "check_no_production_write_tools.py",
    "check_docs.py",
)
FEATURE_BRANCH = "001-schema-migration-guardian"
NINETY_DAYS = re.compile(r"90\s*days?", re.IGNORECASE)
OLD_RETENTION = re.compile(r"\b(?:30d|180d|1y)\b", re.IGNORECASE)
PRODUCTION_PROHIBITION = re.compile(
    r"production\s+(?:data\s+)?(?:write|ddl|mutation)", re.IGNORECASE
)
PROHIBITION_LANGUAGE = re.compile(r"\b(?:prohibit\w*|never|no)\b", re.IGNORECASE)
SECTION_9 = re.compile(
    r"^## 9\.\s.*?$(.*?)(?=^##\s|\Z)",
    re.IGNORECASE | re.MULTILINE | re.DOTALL,
)


def _read(root: Path, relative: str) -> str:
    path = root / relative
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def _section_9(text: str) -> str:
    match = SECTION_9.search(text)
    return match.group(1) if match else ""


def check(root: Path) -> list[str]:
    findings: list[str] = []
    readme = _read(root, "README.md")
    for script in CHECK_SCRIPTS:
        if script not in readme:
            findings.append(f"DOC001 README.md: missing reference to {script}")
    if FEATURE_BRANCH not in readme:
        findings.append(f"DOC001 README.md: missing reference to branch {FEATURE_BRANCH}")

    security = _section_9(_read(root, "docs/security.md"))
    adr = _read(root, "docs/adr/0001-retention-approval-notification.md")
    if not security or not NINETY_DAYS.search(security):
        findings.append("DOC002 docs/security.md §9: 90-day retention statement missing")
    if not NINETY_DAYS.search(adr):
        findings.append("DOC002 ADR-0001: 90-day retention decision missing")
    if OLD_RETENTION.search(security):
        findings.append("DOC003 docs/security.md §9: conflicting per-class retention value")

    constitution = _read(root, "docs/constitution.md") or _read(root, "constitution.md")
    for name, text in (
        ("docs/constitution.md", constitution),
        ("AGENTS.md", _read(root, "AGENTS.md")),
    ):
        if not (PRODUCTION_PROHIBITION.search(text) and PROHIBITION_LANGUAGE.search(text)):
            findings.append(f"DOC004 {name}: production-write prohibition statement missing")
    return findings


def main(argv: list[str] | None = None) -> int:
    root = Path(argv[1]) if argv and len(argv) > 1 else Path(__file__).resolve().parents[2]
    findings = check(root)
    for finding in findings:
        print(finding)
    if findings:
        print(f"FAIL: {len(findings)} documentation consistency violation(s)", file=sys.stderr)
        return 1
    print("OK: documentation consistency checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
