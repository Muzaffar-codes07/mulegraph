"""The MuleGraph FastAPI application."""

from __future__ import annotations

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.app import replay
from api.app.auth import seed_default_users
from api.app.db import Base, SessionLocal, engine, get_db
from api.app.models import DatasetRow
from api.app.routers import (
    accounts,
    admin,
    alerts,
    auth,
    cases,
    complaints,
    datasets,
    results,
    trace,
)
from api.app.schemas import HealthResponse

app = FastAPI(title="MuleGraph API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:8080"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _startup() -> None:
    try:
        Base.metadata.create_all(bind=engine)
        with SessionLocal() as db:
            seed_default_users(db)
    except Exception:
        # Allows unit tests and schema inspection before a live PostgreSQL instance is up.
        pass


@app.get("/health", response_model=HealthResponse)
def health(db: Session = Depends(get_db)) -> HealthResponse:
    level: int | None = None
    try:
        active = db.execute(
            select(DatasetRow).where(DatasetRow.active.is_(True))
        ).scalar_one_or_none()
        if active is not None:
            level = int(active.level)
    except Exception:
        level = None
    return HealthResponse(status="ok", level=level)


app.include_router(auth.router)
app.include_router(datasets.router)
app.include_router(accounts.router)
app.include_router(alerts.router)
app.include_router(cases.router)
app.include_router(complaints.router)
app.include_router(trace.router)
app.include_router(results.router)
app.include_router(admin.router)
app.include_router(replay.router)
