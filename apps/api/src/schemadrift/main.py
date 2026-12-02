import os
from typing import TypedDict

from fastapi import FastAPI

app = FastAPI(title="SchemaDrift API", version="0.0.0")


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
