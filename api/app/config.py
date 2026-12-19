"""Backend runtime configuration read from environment variables."""

from __future__ import annotations

import os
from pathlib import Path

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://mule:mule@localhost:5434/mulegraph",
)
JWT_SECRET = os.getenv("JWT_SECRET", "dev-only-change-me-in-env-file")
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_HOURS = 8

DATA_DIR = Path(os.getenv("DATA_DIR", "data"))
RESULTS_DIR = Path(os.getenv("RESULTS_DIR", "results"))
