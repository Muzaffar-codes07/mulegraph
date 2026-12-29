"""Backend runtime configuration read from environment variables (#33)."""

from __future__ import annotations

import os
from pathlib import Path

PLACEHOLDER_JWT_SECRETS = frozenset(
    {
        "",
        "change-me",
        "changeme",
        "secret",
        "dev-only-change-me-in-env-file",
    }
)
MIN_JWT_SECRET_LEN = 32
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_HOURS = 8

DATA_DIR = Path(os.getenv("DATA_DIR", "data"))
RESULTS_DIR = Path(os.getenv("RESULTS_DIR", "results"))


def get_jwt_secret() -> str:
    """Return the current JWT signing secret from JWT_SECRET."""
    return os.environ.get("JWT_SECRET", "").strip()


def validate_runtime_config() -> str:
    """Refuse to start if JWT_SECRET is missing, a placeholder, or under 32 characters."""
    secret = get_jwt_secret()
    if secret.lower() in PLACEHOLDER_JWT_SECRETS or len(secret) < MIN_JWT_SECRET_LEN:
        raise RuntimeError(
            "JWT_SECRET must be set to a non-placeholder secret of at least 32 characters."
        )
    return secret


def get_demo_users() -> list[tuple[str, str, str, str]]:
    """Return (username, display_name, role, password) tuples configured via env vars."""
    specs = [
        ("priya", "Priya Nair", "investigator", "PRIYA_PASSWORD"),
        ("admin", "MuleGraph Admin", "admin", "ADMIN_PASSWORD"),
    ]
    users: list[tuple[str, str, str, str]] = []
    for username, name, role, env_var in specs:
        password = os.environ.get(env_var, "")
        if password:
            users.append((username, name, role, password))
    return users
