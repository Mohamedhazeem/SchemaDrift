# End-to-end tests

Runs the real stack: Postgres (via `scripts/dev-db.sh`) → migrations → seed → FastAPI on :8000 → Next.js on :3000.

```bash
./scripts/e2e.sh
```

Prerequisites: dev DB up and seeded (`scripts/dev-db.sh start && uv run alembic upgrade head && uv run python scripts/dev_seed.py`),
`apps/web/.env.local` created via `uv run python scripts/dev_auth_keys.py`, and `npx playwright install chromium`.

Individual specs expect the web and API servers to already be running; `scripts/e2e.sh` wires everything together.
