"""Tests for POST /cases/{account_id}/action and GET /cases/{account_id}/audit (#118)."""

from __future__ import annotations

import secrets
from datetime import datetime
from pathlib import Path

import pandas as pd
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
from api.app.models import AccountRow, AuditLogRow, CaseRow, DatasetRow, UserRow
from mulegraph.days import DAY_1

ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = ROOT / "api" / "alembic.ini"


def _migrated_session_factory(db_url: str) -> tuple[sessionmaker, object]:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    engine = make_engine(db_url)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False), engine


def _ts(day: int, hour: int = 0) -> datetime:
    return (DAY_1 + pd.Timedelta(days=day - 1, hours=hour)).to_pydatetime()


@pytest.fixture()
def cases_env(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("PRIYA_PASSWORD", secrets.token_urlsafe(12))
    monkeypatch.setenv("ADMIN_PASSWORD", secrets.token_urlsafe(12))

    db_url = f"sqlite:///{tmp_path / 'cases.db'}"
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

        db.add_all(
            [
                DatasetRow(
                    level=1,
                    seed=42,
                    active=False,
                    n_accounts=1,
                    n_payments=0,
                    n_rings=0,
                    start_ts=_ts(1).isoformat(),
                    end_ts=_ts(46).isoformat(),
                ),
                DatasetRow(
                    level=3,
                    seed=42,
                    active=True,
                    n_accounts=2,
                    n_payments=0,
                    n_rings=0,
                    start_ts=_ts(1).isoformat(),
                    end_ts=_ts(46).isoformat(),
                ),
                AccountRow(
                    level=1,
                    account_id="A000001",
                    bank_id="A",
                    persona="student",
                    opened_at=_ts(1),
                    initial_balance_paise=100_000,
                ),
                AccountRow(
                    level=3,
                    account_id="A000001",
                    bank_id="A",
                    persona="student",
                    opened_at=_ts(1),
                    initial_balance_paise=250_000,
                ),
                AccountRow(
                    level=3,
                    account_id="A000002",
                    bank_id="B",
                    persona="salaried",
                    opened_at=_ts(1),
                    initial_balance_paise=500_000,
                ),
            ]
        )
        db.commit()

    try:
        client = TestClient(app)
        yield client, SessionFactory, engine, priya_headers, admin_headers
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_case_actions_audit(cases_env) -> None:
    client, _SessionFactory, _engine, priya_headers, admin_headers = cases_env

    # Empty history initially
    init_resp = client.get("/cases/A000001/audit", headers=priya_headers)
    assert init_resp.status_code == 200
    assert init_resp.json() == []

    # 1. Investigator adds a note (creates NEW case + audit row)
    r1 = client.post(
        "/cases/A000001/action",
        json={"action": "note", "note": "  Rapid inflows overnight.  "},
        headers=priya_headers,
    )
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["level"] == 3
    assert body1["account_id"] == "A000001"
    assert body1["status"] == "NEW"
    assert body1["notes"] == ["Rapid inflows overnight."]

    # 2. Investigator freezes the NEW case without a note
    r2 = client.post(
        "/cases/A000001/action",
        json={"action": "freeze"},
        headers=priya_headers,
    )
    assert r2.status_code == 200
    assert r2.json()["status"] == "FROZEN"

    # 3. Admin reopens the closed case
    r3 = client.post(
        "/cases/A000001/action",
        json={"action": "reopen"},
        headers=admin_headers,
    )
    assert r3.status_code == 200
    assert r3.json()["status"] == "NEW"

    # 4. Investigator marks it as false alarm with a note
    r4 = client.post(
        "/cases/A000001/action",
        json={"action": "false_alarm", "note": "Verified group trip split."},
        headers=priya_headers,
    )
    assert r4.status_code == 200
    body4 = r4.json()
    assert body4["status"] == "FALSE"
    assert body4["notes"] == ["Rapid inflows overnight.", "Verified group trip split."]

    # Each action wrote one history row, returned oldest first with exact detail shape
    audit_resp = client.get("/cases/A000001/audit", headers=priya_headers)
    assert audit_resp.status_code == 200
    entries = audit_resp.json()
    assert len(entries) == 4
    assert [e["action"] for e in entries] == ["note", "freeze", "reopen", "false_alarm"]
    assert [e["user"] for e in entries] == ["priya", "priya", "admin", "priya"]
    assert [e["detail"] for e in entries] == [
        {"note": "Rapid inflows overnight."},
        {},
        {},
        {"note": "Verified group trip split."},
    ]
    timestamps = [datetime.fromisoformat(e["ts"]) for e in entries]
    assert timestamps == sorted(timestamps)


def test_closed_case_cannot_freeze_or_mark_false_alarm(cases_env) -> None:
    client, _SessionFactory, _engine, priya_headers, _admin_headers = cases_env

    assert (
        client.post(
            "/cases/A000001/action",
            json={"action": "freeze"},
            headers=priya_headers,
        ).status_code
        == 200
    )

    for blocked in ("freeze", "false_alarm"):
        resp = client.post(
            "/cases/A000001/action",
            json={"action": blocked},
            headers=priya_headers,
        )
        assert resp.status_code == 400

    # Notes are still allowed on a closed case
    note_resp = client.post(
        "/cases/A000001/action",
        json={"action": "note", "note": "Bank acknowledged freeze notice."},
        headers=priya_headers,
    )
    assert note_resp.status_code == 200
    assert note_resp.json()["status"] == "FROZEN"

    # Second account marked FALSE also rejects freeze/false_alarm
    assert (
        client.post(
            "/cases/A000002/action",
            json={"action": "false_alarm"},
            headers=priya_headers,
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/cases/A000002/action",
            json={"action": "freeze"},
            headers=priya_headers,
        ).status_code
        == 400
    )


def test_only_admin_can_reopen_and_auth_is_required(cases_env) -> None:
    client, _SessionFactory, _engine, priya_headers, admin_headers = cases_env

    assert client.post("/cases/A000001/action", json={"action": "freeze"}).status_code == 401
    assert client.get("/cases/A000001/audit").status_code == 401

    assert (
        client.post(
            "/cases/A000001/action",
            json={"action": "freeze"},
            headers=priya_headers,
        ).status_code
        == 200
    )

    reopen_priya = client.post(
        "/cases/A000001/action",
        json={"action": "reopen"},
        headers=priya_headers,
    )
    assert reopen_priya.status_code == 403

    reopen_admin = client.post(
        "/cases/A000001/action",
        json={"action": "reopen"},
        headers=admin_headers,
    )
    assert reopen_admin.status_code == 200
    assert reopen_admin.json()["status"] == "NEW"


def test_blank_note_and_missing_account_or_dataset_validation(cases_env) -> None:
    client, SessionFactory, _engine, priya_headers, _admin_headers = cases_env

    blank = client.post(
        "/cases/A000001/action",
        json={"action": "note", "note": "   "},
        headers=priya_headers,
    )
    assert blank.status_code == 400

    missing_acc = client.post(
        "/cases/A999999/action",
        json={"action": "freeze"},
        headers=priya_headers,
    )
    assert missing_acc.status_code == 404
    assert client.get("/cases/A999999/audit", headers=priya_headers).status_code == 404

    with SessionFactory() as db:
        for ds in db.scalars(select(DatasetRow)).all():
            ds.active = False
        db.commit()

    assert (
        client.post(
            "/cases/A000001/action",
            json={"action": "freeze"},
            headers=priya_headers,
        ).status_code
        == 404
    )
    assert client.get("/cases/A000001/audit", headers=priya_headers).status_code == 404


def test_audit_is_scoped_to_active_level(cases_env) -> None:
    client, SessionFactory, _engine, priya_headers, _admin_headers = cases_env

    assert (
        client.post(
            "/cases/A000001/action",
            json={"action": "freeze", "note": "Level 3 freeze"},
            headers=priya_headers,
        ).status_code
        == 200
    )

    # Switch active dataset to level 1 (same account_id exists there)
    with SessionFactory() as db:
        db.get(DatasetRow, 3).active = False
        db.get(DatasetRow, 1).active = True
        db.commit()

    assert client.get("/cases/A000001/audit", headers=priya_headers).json() == []

    r_l1 = client.post(
        "/cases/A000001/action",
        json={"action": "false_alarm", "note": "Level 1 false alarm"},
        headers=priya_headers,
    )
    assert r_l1.status_code == 200
    assert r_l1.json()["level"] == 1
    assert r_l1.json()["status"] == "FALSE"

    l1_audit = client.get("/cases/A000001/audit", headers=priya_headers).json()
    assert len(l1_audit) == 1
    assert l1_audit[0]["action"] == "false_alarm"
    assert l1_audit[0]["detail"] == {"note": "Level 1 false alarm"}


def test_case_and_audit_rollback_together_on_failure(cases_env) -> None:
    _client, SessionFactory, engine, priya_headers, _admin_headers = cases_env
    no_raise_client = TestClient(app, raise_server_exceptions=False)

    def _fail_audit_insert(_mapper, _connection, _target) -> None:
        raise IntegrityError("simulated audit failure", params=None, orig=Exception("boom"))

    event.listen(AuditLogRow, "before_insert", _fail_audit_insert)
    try:
        resp = no_raise_client.post(
            "/cases/A000001/action",
            json={"action": "freeze", "note": "Should roll back"},
            headers=priya_headers,
        )
        assert resp.status_code == 500
    finally:
        event.remove(AuditLogRow, "before_insert", _fail_audit_insert)

    with SessionFactory() as db:
        assert db.scalars(select(CaseRow)).all() == []
        assert db.scalars(select(AuditLogRow)).all() == []
