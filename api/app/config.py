"""Backend runtime configuration read from environment variables."""

from __future__ import annotations

import os
from pathlib import Path

ENV = os.getenv("MULEGRAPH_ENV", "dev").strip().lower()
DEV_JWT_FALLBACK = "dev-only-change-me-in-env-file"
PLACEHOLDER_JWT_SECRETS = {"", "change-me", DEV_JWT_FALLBACK}

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://mule:mule@localhost:5434/mulegraph",
)
JWT_SECRET = os.getenv("JWT_SECRET", "")
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_HOURS = 8

SEED_DEFAULT_USERS = os.getenv(
    "MULEGRAPH_SEED_USERS",
    "1" if ENV in ("dev", "test", "demo") else "0",
).strip().lower() in ("1", "true", "yes")

DATA_DIR = Path(os.getenv("DATA_DIR", "data"))
RESULTS_DIR = Path(os.getenv("RESULTS_DIR", "results"))


def validate_runtime_config() -> None:
    """Fail fast in every mode if JWT_SECRET is missing, a placeholder, or too short."""
    if JWT_SECRET in PLACEHOLDER_JWT_SECRETS or len(JWT_SECRET) < 32:
        raise RuntimeError(
            "JWT_SECRET must be set to a non-placeholder secret of at least 32 characters."
        )
