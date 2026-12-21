"""Backend runtime configuration read from environment variables."""

from __future__ import annotations

import os
from pathlib import Path

ENV = os.getenv("MULEGRAPH_ENV", "dev").strip().lower()
DEV_JWT_FALLBACK = "dev-only-change-me-in-env-file"

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://mule:mule@localhost:5434/mulegraph",
)
JWT_SECRET = os.getenv("JWT_SECRET", DEV_JWT_FALLBACK)
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_HOURS = 8

SEED_DEFAULT_USERS = os.getenv(
    "MULEGRAPH_SEED_USERS",
    "1" if ENV in ("dev", "test", "demo") else "0",
).strip().lower() in ("1", "true", "yes")

DATA_DIR = Path(os.getenv("DATA_DIR", "data"))
RESULTS_DIR = Path(os.getenv("RESULTS_DIR", "results"))


def validate_runtime_config() -> None:
    """Fail fast if production mode is missing an explicit JWT_SECRET."""
    if ENV in ("prod", "production") and (not JWT_SECRET or JWT_SECRET == DEV_JWT_FALLBACK):
        raise RuntimeError(
            "JWT_SECRET must be set to a strong non-default value when MULEGRAPH_ENV=production."
        )
