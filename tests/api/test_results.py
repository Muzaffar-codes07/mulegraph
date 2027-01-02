"""Tests for GET /results and GET /replay/{day}/reveal (#121)."""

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
from api.app.models import AccountTruthRow, DatasetRow, ResultRow, UserRow
from mulegraph.days import DAY_1

ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = ROOT / "api" / "alembic.ini"
RESULTS_FIXTURE = ROOT / "web" / "src" / "api" / "fixtures" / "results.json"


def _migrated_session_factory(db_url: str) -> tuple[sessionmaker, object]:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    engine = make_engine(db_url)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False), engine


@pytest.fixture()
def results_env(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("PRIYA_PASSWORD", secrets.token_urlsafe(12))
    monkeypatch.setenv("ADMIN_PASSWORD", secrets.token_urlsafe(12))

    db_url = f"sqlite:///{tmp_path / 'results.db'}"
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


def _ts(day: int, hour: int, minute: int = 0) -> datetime:
    return (DAY_1 + pd.Timedelta(days=day - 1, hours=hour, minutes=minute)).to_pydatetime()


def _seed_dataset(db: Session, *, level: int = 3, active: bool = True) -> None:
    db.add(
        DatasetRow(
            level=level,
            seed=42,
            active=active,
            n_accounts=10,
            n_payments=10,
            n_rings=1,
            start_ts=str(DAY_1),
            end_ts=str(DAY_1 + pd.Timedelta(days=45)),
        )
    )


def test_results_auth_and_stored_experiments(results_env) -> None:
    client, SessionFactory, priya_headers, _admin_headers = results_env

    assert client.get("/results").status_code == 401

    empty_res = client.get("/results", headers=priya_headers)
    assert empty_res.status_code == 200
    assert empty_res.json() == {}

    fixture_body = json.loads(RESULTS_FIXTURE.read_text(encoding="utf-8"))
    with SessionFactory() as db:
        db.add_all(
            [
                ResultRow(exp_id="e1", level=3, body=fixture_body["e1"]),
                ResultRow(exp_id="e2", level=3, body=fixture_body["e2"]),
            ]
        )
        db.commit()

    res = client.get("/results", headers=priya_headers)
    assert res.status_code == 200
    assert res.json() == fixture_body


def test_reveal_requires_admin_and_valid_day(results_env) -> None:
    client, SessionFactory, priya_headers, admin_headers = results_env

    assert client.get("/replay/34/reveal").status_code == 401
    assert client.get("/replay/34/reveal", headers=priya_headers).status_code == 403
    assert client.get("/replay/34/reveal", headers=admin_headers).status_code == 404

    with SessionFactory() as db:
        _seed_dataset(db)
        db.commit()

    assert client.get("/replay/0/reveal", headers=admin_headers).status_code == 400
    assert client.get("/replay/46/reveal", headers=admin_headers).status_code == 400


def test_reveal_excludes_future_mules_and_non_mules(results_env) -> None:
    client, SessionFactory, _priya_headers, admin_headers = results_env

    with SessionFactory() as db:
        _seed_dataset(db, level=2, active=False)
        _seed_dataset(db, level=3, active=True)
        db.add_all(
            [
                # Recruited before / at the end of day 34 -> revealed on day 34.
                AccountTruthRow(
                    level=3,
                    account_id="A000001",
                    role="mule_l1",
                    ring_id="R001",
                    recruited_at=_ts(30, 12),
                ),
                AccountTruthRow(
                    level=3,
                    account_id="A000002",
                    role="mule_l2",
                    ring_id="R001",
                    recruited_at=_ts(34, 24),
                ),
                AccountTruthRow(
                    level=3,
                    account_id="A000003",
                    role="cashout",
                    ring_id="R001",
                    recruited_at=_ts(34, 23),
                ),
                # Recruited after day 34 -> must NOT be revealed on day 34.
                AccountTruthRow(
                    level=3,
                    account_id="A000004",
                    role="mule_l1",
                    ring_id="R002",
                    recruited_at=_ts(35, 1),
                ),
                AccountTruthRow(
                    level=3,
                    account_id="A000005",
                    role="mule_l2",
                    ring_id="R003",
                    recruited_at=_ts(40, 10),
                ),
                # Non-mule roles and inactive-level mules must never be revealed.
                AccountTruthRow(
                    level=3,
                    account_id="A000006",
                    role="victim",
                    ring_id="R001",
                    recruited_at=_ts(30, 12),
                ),
                AccountTruthRow(
                    level=3,
                    account_id="A000007",
                    role="normal",
                    ring_id=None,
                    recruited_at=None,
                ),
                AccountTruthRow(
                    level=2,
                    account_id="A000008",
                    role="mule_l1",
                    ring_id="R001",
                    recruited_at=_ts(20, 12),
                ),
            ]
        )
        db.commit()

    day34 = client.get("/replay/34/reveal", headers=admin_headers)
    assert day34.status_code == 200
    assert day34.json() == {"mules": ["A000001", "A000002", "A000003"]}
    assert "A000005" not in day34.json()["mules"]

    day40 = client.get("/replay/40/reveal", headers=admin_headers)
    assert day40.status_code == 200
    assert day40.json() == {"mules": ["A000001", "A000002", "A000003", "A000004", "A000005"]}


def test_reveal_without_active_dataset_returns_404(results_env) -> None:
    client, _SessionFactory, _priya_headers, admin_headers = results_env
    res = client.get("/replay/34/reveal", headers=admin_headers)
    assert res.status_code == 404
