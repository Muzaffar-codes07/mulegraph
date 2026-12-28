"""SQLAlchemy 2 database engine, Base, and session management.

Only Alembic creates or migrates tables; application startup never calls create_all.
"""

from __future__ import annotations

import os
from collections.abc import Generator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

DEFAULT_DATABASE_URL = "sqlite:///./mulegraph.db"


class Base(DeclarativeBase):
    """Declarative base shared by all ORM models and Alembic metadata."""


def get_database_url() -> str:
    """Return DATABASE_URL from the environment, falling back to local SQLite for tests."""
    return os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL


def make_engine(url: str) -> Engine:
    """Create a SQLAlchemy engine configured for the target dialect."""
    kwargs: dict[str, object] = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    return create_engine(url, **kwargs)


engine = make_engine(get_database_url())
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
