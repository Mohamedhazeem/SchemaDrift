"""Deterministic source scan forbidding production-write capabilities."""

from __future__ import annotations

import re
import sys
from pathlib import Path

SCAN_DIRS = (
    "apps/api/src",
    "apps/mcp/src",
    "apps/sandbox-runner/src",
    "packages/python/src",
)
FORBIDDEN_NAMES = re.compile(
    r"\b(prod_write|production_write|execute_ddl|run_migration)\b", re.IGNORECASE
)
EXPLAIN_ANALYZE = re.compile(r"\bEXPLAIN\s+ANALYZE\b", re.IGNORECASE)
RAW_SQL_PARAM = re.compile(r"\b(?:sql|sql_text|raw_sql|query_sql)\s*:\s*str\b", re.IGNORECASE)
EXECUTION_PRIMITIVE = re.compile(r"\.execute\s*\(|exec_driver_sql\s*\(|cursor\s*\(", re.IGNORECASE)
SHELL_PRIMITIVE = re.compile(
    r"\bos\.system\s*\(|shell\s*=\s*True|subprocess\.(?:run|Popen|call|check_output)\s*\(",
    re.IGNORECASE,
)


def _source_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for folder in SCAN_DIRS:
        base = root / folder
        if base.is_dir():
            files.extend(sorted(base.rglob("*.py")))
    return files


def check(root: Path) -> list[str]:
    findings: list[str] = []
    for path in _source_files(root):
        rel = path.relative_to(root)
        text = path.read_text(encoding="utf-8", errors="replace")
        has_execution = bool(EXECUTION_PRIMITIVE.search(text))
        for lineno, line in enumerate(text.splitlines(), start=1):
            if line.strip().startswith("#"):
                continue
            if FORBIDDEN_NAMES.search(line):
                findings.append(f"PWR001 {rel}:{lineno} forbidden production-write tool name")
            if EXPLAIN_ANALYZE.search(line):
                findings.append(f"PWR002 {rel}:{lineno} EXPLAIN ANALYZE is forbidden")
            if has_execution and RAW_SQL_PARAM.search(line):
                findings.append(f"PWR003 {rel}:{lineno} raw SQL string execution is forbidden")
            if SHELL_PRIMITIVE.search(line):
                findings.append(f"PWR004 {rel}:{lineno} shell execution is forbidden")
    return findings


def main(argv: list[str] | None = None) -> int:
    root = Path(argv[1]) if argv and len(argv) > 1 else Path(__file__).resolve().parents[2]
    findings = check(root)
    for finding in findings:
        print(finding)
    if findings:
        print(f"FAIL: {len(findings)} forbidden production-write capability(s)", file=sys.stderr)
        return 1
    print("OK: no forbidden production-write capability found")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
