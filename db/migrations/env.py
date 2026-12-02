"""Operator-only Alembic environment.

Applies only the reviewed, versioned ``db/migrations/*.sql`` files. There is no
arbitrary SQL path, no credential in configuration, and no runtime tool surface:
this module is loaded exclusively by the ``alembic`` command.
"""

from __future__ import annotations

import os
import re
from hashlib import sha256
from pathlib import Path

from alembic import context, op
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

REVIEWED_SQL_DIRECTORY = Path(__file__).resolve().parent
SQL_FILE_NAME = re.compile(r"^[0-9]{4}_[a-z0-9_]+\.sql$")
DATABASE_URL_ENV = "DATABASE_URL"
APPLIED_MIGRATIONS_TABLE = "public.schemadrift_applied_migrations"

config = context.config


def reviewed_sql_files() -> list[Path]:
    files = (
        path
        for path in REVIEWED_SQL_DIRECTORY.glob("*.sql")
        if SQL_FILE_NAME.fullmatch(path.name)
    )
    return sorted(files, key=lambda path: path.name)


def database_url() -> str:
    url = os.environ.get(DATABASE_URL_ENV)
    if not url:
        raise RuntimeError("DATABASE_URL is required to apply reviewed migrations")
    return url


def file_digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def run_migrations_offline() -> None:
    context.configure(
        url=database_url(),
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        for path in reviewed_sql_files():
            context.execute(path.read_text(encoding="utf-8"))


def run_migrations_online() -> None:
    engine = create_engine(database_url(), poolclass=NullPool)
    try:
        with engine.connect() as connection:
            migration_context = MigrationContext.configure(connection)
            with Operations.context(migration_context):
                with migration_context.begin_transaction():
                    op.execute(
                        f"CREATE TABLE IF NOT EXISTS {APPLIED_MIGRATIONS_TABLE} ("
                        "filename text PRIMARY KEY, "
                        "sha256 text NOT NULL, "
                        "applied_at timestamptz NOT NULL DEFAULT now())"
                    )
                    applied = dict(
                        connection.execute(
                            text(
                                f"SELECT filename, sha256 FROM {APPLIED_MIGRATIONS_TABLE}"
                            )
                        )
                    )
                    for path in reviewed_sql_files():
                        digest = file_digest(path)
                        if applied.get(path.name) == digest:
                            continue
                        if path.name in applied:
                            raise RuntimeError(
                                f"reviewed migration changed after apply: {path.name}"
                            )
                        op.execute(path.read_text(encoding="utf-8"))
                        op.execute(
                            text(
                                f"INSERT INTO {APPLIED_MIGRATIONS_TABLE} "
                                "(filename, sha256) VALUES (:filename, :sha256)"
                            ).bindparams(filename=path.name, sha256=digest)
                        )
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
