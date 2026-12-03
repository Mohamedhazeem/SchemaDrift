#!/usr/bin/env bash
# End-to-end smoke: db -> migrations -> seed -> api -> web -> playwright
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

cleanup() {
  [[ -n "${API_PID:-}" ]] && kill "$API_PID" 2>/dev/null || true
  [[ -n "${WEB_PID:-}" ]] && kill "$WEB_PID" 2>/dev/null || true
}
trap cleanup EXIT

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

./scripts/dev-db.sh start
uv run alembic upgrade head
uv run python scripts/dev_seed.py

./scripts/dev-api.sh > /tmp/kilo-e2e-api.log 2>&1 &
API_PID=$!

cd apps/web
npm run build
npm run start -- -p 3000 > /tmp/kilo-e2e-web.log 2>&1 &
WEB_PID=$!

for url in http://localhost:8000/health/live http://localhost:3000; do
  for i in $(seq 1 60); do
    if curl -fsS "$url" >/dev/null 2>&1; then break; fi
    sleep 2
  done
done

npx playwright test
