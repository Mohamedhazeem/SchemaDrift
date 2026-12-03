"""Seed the local development database with a demo tenant, user, membership,
profile, one repository snapshot, and one completed sample analysis.

Idempotent (ON CONFLICT DO NOTHING). Local development only: refuses to run
against a non-localhost database unless --allow-remote is passed.

Usage:
    DATABASE_URL=postgresql://postgres:localdev@localhost:5433/schemadrift python scripts/dev_seed.py
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "packages" / "python" / "src"))

import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

TENANT_ID = "00000000-0000-4000-8000-000000000001"
USER_ID = "00000000-0000-4000-8000-000000000002"
PROJECT_ID = "00000000-0000-4000-8000-000000000003"
PROFILE_ID = "00000000-0000-4000-8000-000000000004"
SNAPSHOT_ID = "00000000-0000-4000-8000-000000000005"
SAMPLE_ANALYSIS_ID = "00000000-0000-4000-8000-000000000006"
DEV_ISSUER = "schemadrift-dev"
DEV_SUBJECT = USER_ID  # dev JWTs carry sub = user id
SAMPLE_SQL = b"ALTER TABLE users DROP COLUMN legacy_email;\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-remote", action="store_true")
    args = parser.parse_args()

    database_url = os.environ.get("DATABASE_URL", "").strip()
    if not database_url:
        print("DATABASE_URL is not set", file=sys.stderr)
        return 2
    host = urlparse(database_url).hostname or ""
    if host not in {"localhost", "127.0.0.1", "::1"} and not args.allow_remote:
        print(f"refusing to seed non-local host {host!r}; pass --allow-remote to override", file=sys.stderr)
        return 2

    from schemadrift_core.analysis.parser.adapter import parse_migration

    outcome = parse_migration(SAMPLE_SQL.decode("utf-8"), target_major=18)
    statements = [
        {
            "kind": s.kind,
            "identifiers": list(s.identifiers),
            "span": {"start": s.span.start, "end": s.span.end, "line": s.span.line, "column": s.span.column},
        }
        for s in outcome.statements
    ]
    coverage = {"target_major": 18, "statements": statements, "migration_sha256": hashlib.sha256(SAMPLE_SQL).hexdigest()}
    email_hash = hashlib.sha256(b"dev@schemadrift.local").digest()
    now = datetime.now(UTC)

    with psycopg.connect(database_url, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO app.tenants (id, slug, display_name, status) VALUES (%s, 'dev', 'Dev Workspace', 'active') ON CONFLICT (id) DO NOTHING",
                (TENANT_ID,),
            )
            cur.execute(
                "INSERT INTO app.users (id, oidc_issuer, oidc_subject, email_hash, display_name)"
                " VALUES (%s, %s, %s, %s, 'Dev User') ON CONFLICT DO NOTHING",
                (USER_ID, DEV_ISSUER, DEV_SUBJECT, email_hash),
            )
            cur.execute(
                "INSERT INTO app.tenant_memberships (tenant_id, user_id, role, status)"
                " VALUES (%s, %s, 'owner', 'active') ON CONFLICT (tenant_id, user_id) DO NOTHING",
                (TENANT_ID, USER_ID),
            )
            cur.execute(
                "INSERT INTO app.projects (tenant_id, id, name, description, status, created_by)"
                " VALUES (%s, %s, 'Demo project', 'Seeded local development project', 'active', %s)"
                " ON CONFLICT (tenant_id, id) DO NOTHING",
                (TENANT_ID, PROJECT_ID, USER_ID),
            )
            cur.execute(
                "INSERT INTO app.database_connection_profiles ("
                " tenant_id, id, project_id, display_name, target_environment, secret_ref,"
                " allowed_host_fingerprint, expected_database_name, allowed_schemas,"
                " tls_required, postgres_major_min, postgres_major_max, status, created_by)"
                " VALUES (%s, %s, %s, 'Local Postgres 18', 'local', 'dev-local-password',"
                " 'localhost:5433', 'schemadrift', ARRAY['public']::text[], true, 15, 18, 'active', %s)"
                " ON CONFLICT (tenant_id, id) DO NOTHING",
                (TENANT_ID, PROFILE_ID, PROJECT_ID, USER_ID),
            )
            cur.execute(
                "INSERT INTO app.repository_snapshots ("
                " tenant_id, id, project_id, provider, repository_key, commit_sha,"
                " source_manifest_ref, index_version, file_count, total_bytes, ingest_status)"
                " VALUES (%s, %s, %s, 'sample_fixture', 'dev/demo', '0000000000000000000000000000000000000000',"
                " 'seed/manifest.json', '1.0.0', 0, 0, 'ready')"
                " ON CONFLICT (tenant_id, id) DO NOTHING",
                (TENANT_ID, SNAPSHOT_ID, PROJECT_ID),
            )
            cur.execute(
                "INSERT INTO app.analysis_runs ("
                " tenant_id, id, project_id, database_profile_id, repository_snapshot_id,"
                " requested_by, migration_artifact_ref, migration_sha256, parser_version,"
                " rule_set_version, model_config_version, postgres_server_version, thread_id,"
                " status, started_at, completed_at, created_at, error_code, coverage)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, '1.0.0', '1.0.0', '18.7', %s,"
                " 'complete', %s, %s, %s, NULL, %s::jsonb)"
                " ON CONFLICT (tenant_id, id) DO NOTHING",
                (
                    TENANT_ID,
                    SAMPLE_ANALYSIS_ID,
                    PROJECT_ID,
                    PROFILE_ID,
                    SNAPSHOT_ID,
                    USER_ID,
                    f"{SAMPLE_ANALYSIS_ID}/migration.sql",
                    hashlib.sha256(SAMPLE_SQL).digest(),
                    "1.0.0",
                    f"{TENANT_ID}:{SAMPLE_ANALYSIS_ID}",
                    now,
                    now,
                    now,
                    __import__("json").dumps(coverage),
                ),
            )
        conn.commit()

    print("seed complete:")
    print(f"  tenant_id          = {TENANT_ID}")
    print(f"  user sub           = {USER_ID}  (role: owner)")
    print(f"  project_id         = {PROJECT_ID}")
    print(f"  database_profile   = {PROFILE_ID}  (use as database_profile_id)")
    print(f"  repository_snap    = {SNAPSHOT_ID}  (use as repository_snapshot_id)")
    print(f"  sample analysis    = {SAMPLE_ANALYSIS_ID}  (status: complete)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
