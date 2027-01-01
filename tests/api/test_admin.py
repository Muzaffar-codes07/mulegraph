"""Tests for POST /admin/level and POST /admin/reset (#122)."""

from __future__ import annotations

import secrets
from datetime import datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from api.app.auth import create_access_token, seed_default_users
from api.app.db import get_db, make_engine
from api.app.main import app
from api.app.models import AuditLogRow, CaseRow, DatasetRow, UserRow
from mulegraph.days import DAY_1

ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = ROOT / "api" / "alembic.ini"


def _migrated_session_factory(db_url: str) -> tuple[sessionmaker, object]:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    engine = make_engine(db_url)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False), engine


@pytest.fixture()
def admin_env(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("PRIYA_PASSWORD", secrets.token_urlsafe(12))
    monkeypatch.setenv("ADMIN_PASSWORD", secrets.token_urlsafe(12))

    db_url = f"sqlite:///{tmp_path / 'admin.db'}"
    SessionFactory, engine = _migrated_session_factory(db_url)

    def _override_db():
        db: Session = SessionFactory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    with SessionFactory() as db:
        seed_default_users(db)
        priya = db.query(UserRow).filter_by(username="priya").one()
        admin = db.query(UserRow).filter_by(username="admin").one()
        priya_headers = {"Authorization": f"Bearer {create_access_token(priya)}"}
        admin_headers = {"Authorization": f"Bearer {create_access_token(admin)}"}

    try:
        client = TestClient(app)
        yield client, SessionFactory, priya_headers, admin_headers
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _seed_dataset(db: Session, *, level: int, active: bool) -> None:
    start_ts = DAY_1.to_pydatetime()
    end_ts = datetime(2026, 7, 15, 23, 59, 59)
    db.add(
        DatasetRow(
            level=level,
            seed=42,
            active=active,
            n_accounts=10,
            n_payments=10,
            n_rings=1,
            start_ts=start_ts.isoformat(),
            end_ts=end_ts.isoformat(),
        )
    )


def test_admin_endpoints_require_admin_role(admin_env) -> None:
    client, SessionFactory, priya_headers, _admin_headers = admin_env

    with SessionFactory() as db:
        _seed_dataset(db, level=1, active=True)
        _seed_dataset(db, level=3, active=False)
        db.commit()

    assert client.post("/admin/level", json={"level": 3}).status_code == 401
    assert client.post("/admin/reset").status_code == 401

    assert client.post("/admin/level", json={"level": 3}, headers=priya_headers).status_code == 403
    assert client.post("/admin/reset", headers=priya_headers).status_code == 403


def test_admin_switch_level_and_not_found(admin_env) -> None:
    client, SessionFactory, _priya_headers, admin_headers = admin_env

    with SessionFactory() as db:
        _seed_dataset(db, level=1, active=True)
        _seed_dataset(db, level=3, active=False)
        db.commit()

    missing = client.post("/admin/level", json={"level": 2}, headers=admin_headers)
    assert missing.status_code == 404

    res = client.post("/admin/level", json={"level": 3}, headers=admin_headers)
    assert res.status_code == 200
    assert res.json() == {"level": 3}

    with SessionFactory() as db:
        rows = {row.level: row.active for row in db.scalars(select(DatasetRow)).all()}
        assert rows == {1: False, 3: True}


def test_admin_reset(admin_env) -> None:
    client, SessionFactory, priya_headers, admin_headers = admin_env

    with SessionFactory() as db:
        priya = db.scalar(select(UserRow).where(UserRow.username == "priya"))
        assert priya is not None
        now = DAY_1.to_pydatetime()
        db.add_all(
            [
                CaseRow(
                    level=3,
                    account_id="A001",
                    status="FROZEN",
                    assigned_to="priya",
                    notes=["Hold placed"],
                    created_at=now,
                    updated_at=now,
                ),
                CaseRow(
                    level=1,
                    account_id="A002",
                    status="FALSE",
                    assigned_to="priya",
                    notes=[],
                    created_at=now,
                    updated_at=now,
                ),
                AuditLogRow(
                    user_id=priya.id,
                    username=priya.username,
                    action="freeze",
                    target="case:3:A001",
                    ts=now,
                    detail={"note": "Hold placed"},
                ),
            ]
        )
        db.commit()

    assert client.post("/admin/reset", headers=priya_headers).status_code == 403

    res = client.post("/admin/reset", headers=admin_headers)
    assert res.status_code == 200
    assert res.json() == {"cases_deleted": 2}

    with SessionFactory() as db:
        assert db.scalars(select(CaseRow)).all() == []
        logs = db.scalars(select(AuditLogRow).order_by(AuditLogRow.id.asc())).all()
        assert len(logs) == 2
        assert logs[0].action == "freeze"
        assert logs[0].username == "priya"
        assert logs[0].target == "case:3:A001"
        assert logs[1].action == "reset"
        assert logs[1].username == "admin"
        assert logs[1].target == "cases"
        assert logs[1].detail == {"cases_deleted": 2}

    res_empty = client.post("/admin/reset", headers=admin_headers)
    assert res_empty.status_code == 200
    assert res_empty.json() == {"cases_deleted": 0}


def test_admin_reset_rolls_back_on_audit_failure(admin_env) -> None:
    _client, SessionFactory, _priya_headers, admin_headers = admin_env
    no_raise_client = TestClient(app, raise_server_exceptions=False)

    with SessionFactory() as db:
        now = DAY_1.to_pydatetime()
        db.add(
            CaseRow(
                level=3,
                account_id="A001",
                status="FROZEN",
                assigned_to="priya",
                notes=[],
                created_at=now,
                updated_at=now,
            )
        )
        db.commit()

    def _fail_audit(_mapper, _connection, _target) -> None:
        raise IntegrityError("simulated audit failure", params=None, orig=Exception("boom"))

    event.listen(AuditLogRow, "before_insert", _fail_audit)
    try:
        res = no_raise_client.post("/admin/reset", headers=admin_headers)
        assert res.status_code == 500
    finally:
        event.remove(AuditLogRow, "before_insert", _fail_audit)

    with SessionFactory() as db:
        assert len(db.scalars(select(CaseRow)).all()) == 1
        assert db.scalars(select(AuditLogRow)).all() == []
