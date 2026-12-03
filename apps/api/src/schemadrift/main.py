import logging
import os
from typing import TypedDict

from fastapi import FastAPI

from schemadrift.api.auth_config import PostgresReplayCache, build_auth
from schemadrift.api.middleware_auth import AuthMiddleware
from schemadrift.api.routers import analyses, approvals, events
from schemadrift.api.security_headers import SecurityHeadersMiddleware

logger = logging.getLogger(__name__)

app = FastAPI(title="SchemaDrift API", version="0.0.0")

_verifier, _resolver = build_auth()
if _verifier is not None:
    _database_url = os.environ.get("DATABASE_URL", "").strip()
    _replay_cache = PostgresReplayCache(_database_url) if _database_url else None
    app.add_middleware(
        AuthMiddleware,
        verifier=_verifier,
        membership_resolver=_resolver,
        replay_cache=_replay_cache,
    )
else:
    logger.warning(
        "SCHEMADRIFT_AUTH_MODE=disabled: all API endpoints are unauthenticated. Test use only."
    )
# Security headers are added last so they also wrap authentication failures.
app.add_middleware(SecurityHeadersMiddleware)
app.include_router(analyses.router)
app.include_router(approvals.router)
app.include_router(events.router)


class HealthStatus(TypedDict):
    status: str


class ReadyStatus(TypedDict):
    status: str
    database_configured: bool


@app.get("/health/live")
async def liveness() -> HealthStatus:
    return {"status": "ok"}


@app.get("/health/ready")
async def readiness() -> ReadyStatus:
    database_url = os.environ.get("DATABASE_URL", "")
    return {"status": "ok", "database_configured": bool(database_url)}
