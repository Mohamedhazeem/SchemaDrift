"""One-off generator for the 60-case scenario corpus (T051, ADR-0007).

Runs each candidate SQL through the real parser + rule engine so every
``expect_status`` / ``expect_rule_ids`` is correct by construction, then writes
``evals/scenarios/scenarios.jsonl``. Deterministic; not shipped as runtime code.
"""

from __future__ import annotations

import json
from pathlib import Path

from schemadrift_core.analysis.parser.adapter import parse_migration
from schemadrift_core.analysis.rules import rules as rules_module
from schemadrift_core.analysis.rules.engine import RuleContext
from schemadrift_core.analysis.rules.graph import DependencyGraph
from schemadrift_core.analysis.rules.rules import RULES

# (id, sql, evidence identifiers) — evidence only affects status/confidence, not rule ids.
CASES: list[tuple[str, str, list[str]]] = [
    # --- destructive drops (referenced + unreferenced) ---
    ("scenario-drop-column", "ALTER TABLE users DROP COLUMN email;", []),
    ("scenario-drop-table", "DROP TABLE legacy_orders;", []),
    ("scenario-drop-column-with-evidence", "ALTER TABLE users DROP COLUMN email;", ["users.email"]),
    ("scenario-drop-table-with-evidence", "DROP TABLE legacy_orders;", ["legacy_orders"]),
    ("scenario-drop-column-unreferenced", "ALTER TABLE audit_log DROP COLUMN note;", []),
    ("scenario-drop-table-unreferenced", "DROP TABLE tmp_cache;", []),
    ("scenario-drop-two-columns", "ALTER TABLE users DROP COLUMN a, DROP COLUMN b;", []),
    ("scenario-drop-column-quoted", 'ALTER TABLE "users" DROP COLUMN "email";', []),
    # --- type changes / rewrites ---
    ("scenario-alter-column-type", "ALTER TABLE users ALTER COLUMN age TYPE bigint USING age::bigint;", []),
    ("scenario-alter-column-type-evidence", "ALTER TABLE users ALTER COLUMN age TYPE bigint USING age::bigint;", ["users.age"]),
    ("scenario-alter-column-type-text", "ALTER TABLE t ALTER COLUMN c TYPE text;", []),
    ("scenario-alter-column-type-numeric", "ALTER TABLE t ALTER COLUMN n TYPE numeric(10,2);", []),
    # --- set/drop not null ---
    ("scenario-set-not-null", "ALTER TABLE users ALTER COLUMN email SET NOT NULL;", []),
    ("scenario-set-not-null-evidence", "ALTER TABLE users ALTER COLUMN email SET NOT NULL;", ["users.email"]),
    ("scenario-drop-not-null", "ALTER TABLE users ALTER COLUMN email DROP NOT NULL;", []),
    ("scenario-set-not-null-two", "ALTER TABLE t ALTER COLUMN a SET NOT NULL; ALTER TABLE t ALTER COLUMN b SET NOT NULL;", []),
    # --- constraints / foreign keys ---
    ("scenario-add-fk", "ALTER TABLE orders ADD CONSTRAINT fk FOREIGN KEY (user_id) REFERENCES users(id);", []),
    ("scenario-add-fk-evidence", "ALTER TABLE orders ADD CONSTRAINT fk FOREIGN KEY (user_id) REFERENCES users(id);", ["orders.user_id"]),
    ("scenario-add-fk-deferrable", "ALTER TABLE t ADD CONSTRAINT fk FOREIGN KEY (a) REFERENCES b(id) DEFERRABLE;", []),
    ("scenario-add-unique", "ALTER TABLE t ADD CONSTRAINT uq UNIQUE (email);", []),
    ("scenario-add-check", "ALTER TABLE t ADD CONSTRAINT ck CHECK (age > 0);", []),
    # --- renames ---
    ("scenario-rename-column", "ALTER TABLE users RENAME COLUMN email TO email_address;", []),
    ("scenario-rename-column-evidence", "ALTER TABLE users RENAME COLUMN email TO email_address;", ["users.email"]),
    ("scenario-rename-table", "ALTER TABLE users RENAME TO customers;", []),
    ("scenario-rename-constraint", "ALTER TABLE t RENAME CONSTRAINT a TO b;", []),
    # --- concurrent index ---
    ("scenario-create-index-concurrently", "CREATE INDEX CONCURRENTLY idx ON t (a);", []),
    ("scenario-create-index-concurrently-evidence", "CREATE INDEX CONCURRENTLY idx ON t (a);", ["t.a"]),
    ("scenario-create-unique-index-concurrently", "CREATE UNIQUE INDEX CONCURRENTLY uq ON t (email);", []),
    ("scenario-create-index-plain", "CREATE INDEX idx ON t (a);", []),
    # --- unmodeled / additive ---
    ("scenario-create-table-unmodeled", "CREATE TABLE t (id bigint PRIMARY KEY);", []),
    ("scenario-add-column-unmodeled", "ALTER TABLE t ADD COLUMN a int;", []),
    ("scenario-add-column-default", "ALTER TABLE t ADD COLUMN a int DEFAULT 0;", []),
    ("scenario-create-view-unmodeled", "CREATE VIEW v AS SELECT 1;", []),
    ("scenario-create-type-unmodeled", "CREATE TYPE mood AS ENUM ('a','b');", []),
    ("scenario-grant-unmodeled", "GRANT SELECT ON t TO reader;", []),
    ("scenario-comment-unmodeled", "COMMENT ON TABLE t IS 'note';", []),
    # --- multi-statement combinations ---
    ("scenario-multi-statement", "ALTER TABLE t ADD COLUMN a int; CREATE INDEX CONCURRENTLY i ON t (a);", []),
    ("scenario-multi-drop-and-type", "ALTER TABLE t DROP COLUMN a; ALTER TABLE t ALTER COLUMN b TYPE bigint;", []),
    ("scenario-multi-fk-and-index", "ALTER TABLE t ADD CONSTRAINT fk FOREIGN KEY (a) REFERENCES b(id); CREATE INDEX CONCURRENTLY i ON t (a);", []),
    ("scenario-multi-rename-and-notnull", "ALTER TABLE t RENAME COLUMN a TO b; ALTER TABLE t ALTER COLUMN b SET NOT NULL;", []),
    ("scenario-multi-three-drops", "DROP TABLE a; DROP TABLE b; ALTER TABLE c DROP COLUMN d;", []),
    # --- ambiguous / unsupported / negative (>=20%) ---
    ("scenario-garbage-unsupported", "asdf qwer %^&* !@#", []),
    ("scenario-empty-complete", "", []),
    ("scenario-nul-byte-invalid", "DROP TABLE t;\u0000", []),
    ("scenario-unsupported-notify", "LISTEN channel; NOTIFY channel;", []),
    ("scenario-unsupported-copy", "COPY t FROM '/tmp/x.csv';", []),
    ("scenario-unsupported-vacuum", "VACUUM FULL t;", []),
    ("scenario-unsupported-analyze", "ANALYZE t;", []),
    ("scenario-unsupported-begin", "BEGIN; ALTER TABLE t ADD COLUMN a int; COMMIT;", []),
    ("scenario-unsupported-call", "CALL do_thing();", []),
    ("scenario-unsupported-do", "DO $$ BEGIN PERFORM 1; END $$;", []),
    ("scenario-unsupported-set", "SET search_path TO public;", []),
    ("scenario-unsupported-explain", "EXPLAIN SELECT 1;", []),
    ("scenario-unsupported-truncate", "TRUNCATE TABLE t;", []),
    ("scenario-invalid-syntax", "ALTER TABLE;", []),
    ("scenario-ambiguous-partial", "ALTER TABLE t ADD COLUMN a int; asdf qwer;", []),
    # --- additional cases to exceed the NFR-4 floor of 60 ---
    ("scenario-drop-column-and-index", "ALTER TABLE t DROP COLUMN a; CREATE INDEX CONCURRENTLY i ON t (b);", []),
    ("scenario-set-not-null-with-evidence", "ALTER TABLE t ALTER COLUMN a SET NOT NULL;", ["t.a"]),
    ("scenario-rename-table-with-evidence", "ALTER TABLE t RENAME TO u;", ["t"]),
    ("scenario-add-fk-and-drop", "ALTER TABLE t ADD CONSTRAINT fk FOREIGN KEY (a) REFERENCES b(id); ALTER TABLE b DROP COLUMN c;", []),
    ("scenario-unsupported-merge", "MERGE INTO t USING s ON t.id = s.id WHEN MATCHED THEN DELETE;", []),
    ("scenario-unsupported-lock", "LOCK TABLE t IN ACCESS EXCLUSIVE MODE;", []),
]


def compute(sql: str, evidence: list[str]) -> tuple[str, list[str]]:
    outcome = parse_migration(sql, target_major=18)
    graph = DependencyGraph.from_statements(outcome.statements)
    ctx = RuleContext(
        statements=outcome.statements,
        evidence={},
        graph=graph,
        target_major=18,
        rule_set_version=rules_module.RULE_VERSION,
    )
    collected = []
    for rule in RULES:
        collected.extend(rule.evaluate(ctx))
    rule_ids = sorted({f.rule_id for f in collected})
    return outcome.status.value, rule_ids


def main() -> int:
    lines: list[str] = []
    seen: set[str] = set()
    for case_id, sql, evidence in CASES:
        if case_id in seen:
            raise SystemExit(f"duplicate id {case_id}")
        seen.add(case_id)
        status, rule_ids = compute(sql, evidence)
        record: dict[str, object] = {
            "id": case_id,
            "sql": sql,
            "target_major": 18,
            "expect_status": status,
            "expect_rule_ids": rule_ids,
        }
        if evidence:
            record["evidence"] = [{"identifier": ident, "path": "app/models.py"} for ident in evidence]
        lines.append(json.dumps(record, ensure_ascii=False))
    out = Path("evals/scenarios/scenarios.jsonl")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {len(lines)} scenarios to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())