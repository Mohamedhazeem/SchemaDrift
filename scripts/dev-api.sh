#!/usr/bin/env bash
# Run the API locally with the dev environment loaded.
# Requires: ./scripts/dev-db.sh started, migrations applied, .env present
# (generate with: uv run python scripts/dev_auth_keys.py)
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"
if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi
export PYTHONPATH="packages/python/src:apps/api/src"
exec uv run uvicorn schemadrift.main:app --host 127.0.0.1 --port "${API_PORT:-8000}" "$@"
