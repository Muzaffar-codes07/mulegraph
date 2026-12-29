"""JWT authentication, bcrypt password hashing, and RBAC dependencies (#33)."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from passlib.context import CryptContext
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.app import config
from api.app.db import get_db
from api.app.models import UserRow

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
bearer_scheme = HTTPBearer(auto_error=False)
_DUMMY_HASH = pwd_context.hash(secrets.token_hex(16))


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    return pwd_context.verify(plain_password, password_hash)


def dummy_verify(plain_password: str) -> None:
    """Constant-time guard when login username does not exist."""
    pwd_context.verify(plain_password, _DUMMY_HASH)


def create_access_token(user: UserRow) -> str:
    secret = config.validate_runtime_config()
    now = datetime.now(UTC)
    payload = {
        "sub": str(user.id),
        "username": user.username,
        "role": user.role,
        "name": user.name,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=config.JWT_EXPIRE_HOURS)).timestamp()),
    }
    return jwt.encode(payload, secret, algorithm=config.JWT_ALGORITHM)


def decode_token(token: str) -> dict[str, Any]:
    secret = config.validate_runtime_config()
    try:
        return jwt.decode(
            token,
            secret,
            algorithms=[config.JWT_ALGORITHM],
            options={"require": ["exp", "sub"]},
        )
    except jwt.PyJWTError as err:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from err


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> UserRow:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token",
        )
    payload = decode_token(credentials.credentials)
    try:
        user_id = int(payload["sub"])
    except (KeyError, ValueError, TypeError) as err:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token subject",
        ) from err
    user = db.get(UserRow, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )
    return user


def require_admin(user: Annotated[UserRow, Depends(get_current_user)]) -> UserRow:
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin role required",
        )
    return user


def seed_default_users(db: Session) -> int:
    """Create or update demo users from PRIYA_PASSWORD and ADMIN_PASSWORD env vars."""
    changed = 0
    for username, name, role, password in config.get_demo_users():
        existing = db.execute(
            select(UserRow).where(UserRow.username == username)
        ).scalar_one_or_none()
        if existing is None:
            db.add(
                UserRow(
                    username=username,
                    name=name,
                    role=role,
                    password_hash=hash_password(password),
                )
            )
            changed += 1
        elif not verify_password(password, existing.password_hash):
            existing.password_hash = hash_password(password)
            changed += 1
    if changed:
        db.commit()
    return changed
