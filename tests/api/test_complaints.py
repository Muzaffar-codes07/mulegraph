"""Tests for GET /complaints?before= (#120)."""

from __future__ import annotations

import json
import secrets
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from api.app.auth import create_access_token, seed_default_users
from api.app.db import get_db, make_engine
from api.app.main import app
from api.app.models import ComplaintRow, DatasetRow, UserRow
from mulegraph.days import DAY_1

ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = ROOT / "api" / "alembic.ini"
COMPLAINTS_FIXTURE = ROOT / "web" / "src" / "api" / "fixtures" / "complaints.json"


def _migrated_session_factory(db_url: str) -> tuple[sessionmaker, object]:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    engine = make_engine(db_url)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False), engine


@pytest.fixture()
def complaints_env(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("PRIYA_PASSWORD", secrets.token_urlsafe(12))
    monkeypatch.setenv("ADMIN_PASSWORD", secrets.token_urlsafe(12))

    db_url = f"sqlite:///{tmp_path / 'complaints.db'}"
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
        user = db.query(UserRow).filter_by(username="priya").one()
        token = create_access_token(user)

    try:
        client = TestClient(app)
        headers = {"Authorization": f"Bearer {token}"}
        yield client, SessionFactory, headers
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _seed_datasets_and_complaints(db: Session) -> list[dict]:
    fixture_rows = json.loads(COMPLAINTS_FIXTURE.read_text(encoding="utf-8"))
    end_ts = str(DAY_1 + pd.Timedelta(days=45))
    db.add_all(
        [
            DatasetRow(
                level=2,
                seed=42,
                active=False,
                n_accounts=10,
                n_payments=10,
                n_rings=1,
                start_ts=str(DAY_1),
                end_ts=end_ts,
            ),
            DatasetRow(
                level=3,
                seed=42,
                active=True,
                n_accounts=10,
                n_payments=10,
                n_rings=1,
                start_ts=str(DAY_1),
                end_ts=end_ts,
            ),
        ]
    )
    # Inactive level 2 complaint must never leak into GET /complaints for active level 3.
    db.add(
        ComplaintRow(
            level=2,
            complaint_id="C9999",
            victim_account="A000001",
            txn_id=9999,
            amount_paise=123_400,
            reported_at=datetime.fromisoformat("2026-07-04T23:59:00"),
        )
    )
    for idx, row in enumerate(fixture_rows, start=1):
        db.add(
            ComplaintRow(
                level=3,
                complaint_id=row["complaint_id"],
                victim_account=row["victim_account"],
                txn_id=idx,
                amount_paise=row["amount_paise"],
                reported_at=datetime.fromisoformat(row["reported_at"]),
            )
        )
    db.commit()
    return fixture_rows


def test_complaints_require_login_and_active_dataset(complaints_env) -> None:
    client, _SessionFactory, headers = complaints_env

    assert client.get("/complaints").status_code == 401
    assert client.get("/complaints", headers=headers).status_code == 404


def test_complaints_newest_first_active_level_and_fixture_shape(complaints_env) -> None:
    client, SessionFactory, headers = complaints_env
    with SessionFactory() as db:
        fixture_rows = _seed_datasets_and_complaints(db)

    res = client.get("/complaints", headers=headers)
    assert res.status_code == 200
    body = res.json()

    expected = list(reversed(fixture_rows))
    assert body == expected
    assert set(body[0].keys()) == set(fixture_rows[0].keys())


def test_complaints_before_filter_and_validation(complaints_env) -> None:
    client, SessionFactory, headers = complaints_env
    with SessionFactory() as db:
        _seed_datasets_and_complaints(db)

    # Exact timestamp of C0220 includes C0220, C0219, C0218 (newest first) and excludes C0221.
    res = client.get("/complaints?before=2026-07-04T18:05:00", headers=headers)
    assert res.status_code == 200
    assert [row["complaint_id"] for row in res.json()] == ["C0220", "C0219", "C0218"]

    # Earlier than all complaints returns an empty list.
    empty = client.get("/complaints?before=2026-07-04T09:00:00", headers=headers)
    assert empty.status_code == 200
    assert empty.json() == []

    # Blank before= returns all complaints for the active level.
    blank = client.get("/complaints?before=", headers=headers)
    assert blank.status_code == 200
    assert [row["complaint_id"] for row in blank.json()] == ["C0221", "C0220", "C0219", "C0218"]

    # Invalid simulated timestamps return 400.
    assert client.get("/complaints?before=bad-ts", headers=headers).status_code == 400
    assert client.get("/complaints?before=now", headers=headers).status_code == 400
    assert client.get("/complaints?before=2026-07-04T18:05:00Z", headers=headers).status_code == 400
