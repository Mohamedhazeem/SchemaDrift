import os
from typing import TypedDict

from fastapi import FastAPI

from schemadrift.api.routers import analyses, approvals, events
from schemadrift.api.security_headers import SecurityHeadersMiddleware

app = FastAPI(title="SchemaDrift API", version="0.0.0")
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
