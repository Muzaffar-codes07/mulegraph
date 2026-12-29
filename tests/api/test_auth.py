"""Tests for JWT login, bcrypt hashing, RBAC roles, and startup secret validation (#33)."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated

import jwt
import pytest
from alembic import command
from alembic.config import Config
from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from api.app import config
from api.app.auth import get_current_user, require_admin, seed_default_users
from api.app.db import get_db, make_engine
from api.app.main import app
from api.app.models import UserRow

ALEMBIC_INI = Path(__file__).resolve().parents[2] / "api" / "alembic.ini"


def _migrated_session_factory(db_url: str) -> tuple[sessionmaker, object]:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    engine = make_engine(db_url)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False), engine


@pytest.fixture()
def auth_client(tmp_path: Path, monkeypatch):
    jwt_secret = secrets.token_hex(32)
    priya_pw = secrets.token_urlsafe(12)
    admin_pw = secrets.token_urlsafe(12)

    monkeypatch.setenv("JWT_SECRET", jwt_secret)
    monkeypatch.setenv("PRIYA_PASSWORD", priya_pw)
    monkeypatch.setenv("ADMIN_PASSWORD", admin_pw)

    db_url = f"sqlite:///{tmp_path / 'auth.db'}"
    SessionFactory, engine = _migrated_session_factory(db_url)

    def _override_db():
        db: Session = SessionFactory()
        try:
            yield db
        finally:
            db.close()

    test_router = APIRouter()

    @test_router.get("/_test/protected")
    def _protected(user: Annotated[UserRow, Depends(get_current_user)]) -> dict[str, str]:
        return {"username": user.username, "role": user.role}

    @test_router.get("/_test/admin-only")
    def _admin_only(user: Annotated[UserRow, Depends(require_admin)]) -> dict[str, str]:
        return {"username": user.username, "role": user.role}

    app.include_router(test_router)
    app.dependency_overrides[get_db] = _override_db

    with SessionFactory() as db:
        seed_default_users(db)

    try:
        client = TestClient(app)
        yield client, SessionFactory, jwt_secret, priya_pw, admin_pw
    finally:
        app.dependency_overrides.clear()
        app.router.routes = [
            r
            for r in app.router.routes
            if getattr(r, "path", "") not in {"/_test/protected", "/_test/admin-only"}
        ]
        engine.dispose()


def _post_login(client: TestClient, username: str, secret: str):
    return client.post("/auth/login", json={"username": username, "password": secret})


def test_auth_roles(auth_client) -> None:
    client, SessionFactory, jwt_secret, priya_pw, admin_pw = auth_client

    # Passwords in DB are hashed with bcrypt, never stored in plaintext.
    with SessionFactory() as db:
        priya_row = db.scalar(select(UserRow).where(UserRow.username == "priya"))
        assert priya_row is not None
        assert priya_row.password_hash != priya_pw
        assert priya_row.password_hash.startswith("$2")

    # Wrong password and unknown user both return 401.
    assert _post_login(client, "priya", f"{priya_pw}-bad").status_code == 401
    assert _post_login(client, "nobody", priya_pw).status_code == 401

    # Unauthenticated requests to protected routes return 401.
    assert client.get("/auth/me").status_code == 401
    assert client.get("/_test/protected").status_code == 401
    assert client.get("/_test/admin-only").status_code == 401

    # Investigator login returns {access_token, role, name} with an 8-hour token.
    res_priya = _post_login(client, "priya", priya_pw)
    assert res_priya.status_code == 200
    body = res_priya.json()
    assert set(body) == {"access_token", "role", "name"}
    assert body["role"] == "investigator"
    payload = jwt.decode(body["access_token"], jwt_secret, algorithms=[config.JWT_ALGORITHM])
    assert payload["exp"] - payload["iat"] == 8 * 3600

    priya_headers = {"Authorization": f"Bearer {body['access_token']}"}
    assert client.get("/_test/protected", headers=priya_headers).status_code == 200
    # Investigator on an admin route gets 403.
    assert client.get("/_test/admin-only", headers=priya_headers).status_code == 403

    # Admin can access both protected and admin-only routes.
    res_admin = _post_login(client, "admin", admin_pw)
    assert res_admin.status_code == 200
    assert res_admin.json()["role"] == "admin"
    admin_headers = {"Authorization": f"Bearer {res_admin.json()['access_token']}"}
    assert client.get("/_test/protected", headers=admin_headers).status_code == 200
    assert client.get("/_test/admin-only", headers=admin_headers).status_code == 200

    # Expired token returns 401.
    expired = jwt.encode(
        {
            "sub": payload["sub"],
            "exp": int((datetime.now(UTC) - timedelta(minutes=1)).timestamp()),
        },
        jwt_secret,
        algorithm=config.JWT_ALGORITHM,
    )
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401


@pytest.mark.parametrize("bad_secret", ["", "change-me", "x" * 31])
def test_refuses_to_start_with_invalid_jwt_secret(
    tmp_path: Path, monkeypatch, bad_secret: str
) -> None:
    if bad_secret:
        monkeypatch.setenv("JWT_SECRET", bad_secret)
    else:
        monkeypatch.delenv("JWT_SECRET", raising=False)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'bad_secret.db'}")

    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        with TestClient(app):
            pass


def test_seed_skips_when_env_passwords_are_unset(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("PRIYA_PASSWORD", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    SessionFactory, engine = _migrated_session_factory(f"sqlite:///{tmp_path / 'empty_users.db'}")
    try:
        with SessionFactory() as db:
            assert seed_default_users(db) == 0
            assert db.scalar(select(func.count()).select_from(UserRow)) == 0
    finally:
        engine.dispose()
