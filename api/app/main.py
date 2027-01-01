"""The MuleGraph API. Run it with: uvicorn api.app.main:app --reload"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from api.app import config, replay
from api.app.auth import seed_default_users
from api.app.db import SessionLocal
from api.app.routers import accounts, admin, alerts, auth, cases, complaints, results, trace

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    config.validate_runtime_config()
    try:
        with SessionLocal() as db:
            seed_default_users(db)
    except SQLAlchemyError as exc:
        logger.warning("Skipping demo user seeding during startup: %s", exc)
    yield


app = FastAPI(title="MuleGraph API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:8080"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class Health(BaseModel):
    status: str
    level: int | None


@app.get("/health")
def health() -> Health:
    # level is the active dataset. It stays null until the dataset router/config exists.
    return Health(status="ok", level=None)


app.include_router(auth.router)
app.include_router(alerts.router)
app.include_router(accounts.router)
app.include_router(cases.router)
app.include_router(results.router)
app.include_router(complaints.router)
app.include_router(trace.router)
app.include_router(admin.router)
app.include_router(replay.router)
