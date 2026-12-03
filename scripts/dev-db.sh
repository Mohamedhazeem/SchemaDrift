#!/usr/bin/env bash
# Local development database helper for SchemaDrift.
#
# The database runs ONLY when you explicitly start it (restart policy: no).
# It does not auto-start at boot, does not restart on its own, and is never
# started by other tools — run `start` when you need it, `stop` when you are
# done. Data persists in a named volume until you explicitly wipe it with
# `reset`.
#
# Subcommands:
#   start   start the database and wait until healthy (idempotent)
#   stop    stop the database; data is preserved
#   reset   stop and DELETE all data (fresh empty database on next start)
#   status  show container and health status
#   url     print the DATABASE_URL for this instance
#   logs    tail the database logs
#
# Environment overrides:
#   LOCAL_DB_PORT     host port (default 5433; 5432 is often a system PostgreSQL)
#   LOCAL_DB_PASSWORD postgres superuser password (default: localdev)
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPOSE_FILE="$REPO_ROOT/infra/local-db/docker-compose.yml"
export LOCAL_DB_PORT="${LOCAL_DB_PORT:-5433}"
export LOCAL_DB_PASSWORD="${LOCAL_DB_PASSWORD:-localdev}"

compose() {
  docker compose -f "$COMPOSE_FILE" "$@"
}

wait_healthy() {
  local deadline=$((SECONDS + 120))
  while (( SECONDS < deadline )); do
    local state
    state="$(docker inspect -f '{{.State.Health.Status}}' schemadrift-local-db 2>/dev/null || echo missing)"
    if [[ "$state" == "healthy" ]]; then
      echo "Local database is healthy at localhost:${LOCAL_DB_PORT}"
      return 0
    fi
    sleep 2
  done
  echo "Timed out waiting for the database to become healthy." >&2
  docker logs schemadrift-local-db >&2 || true
  return 1
}

cmd="${1:-help}"
case "$cmd" in
  start)
    compose up -d db
    wait_healthy
    "$0" url
    ;;
  stop)
    compose down
    echo "Local database stopped (data preserved)."
    ;;
  reset)
    compose down -v
    echo "Local database stopped and ALL DATA WIPED. Run '$0 start' for a fresh database."
    ;;
  status)
    docker ps -a --filter name=schemadrift-local-db --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
    ;;
  url)
    echo "postgresql://postgres:${LOCAL_DB_PASSWORD}@localhost:${LOCAL_DB_PORT}/schemadrift"
    ;;
  logs)
    compose logs -f db
    ;;
  help|*)
    sed -n '2,20p' "${BASH_SOURCE[0]}"
    ;;
esac
