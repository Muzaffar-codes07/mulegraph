"""Tests for GET /alerts matching mulegraph/queue.py and case lifecycle rules (#116)."""

from __future__ import annotations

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
from api.app.models import AccountRow, CaseRow, DatasetRow, ExplanationRow, ScoreRow, UserRow
from mulegraph.days import DAY_1, day_bounds
from mulegraph.queue import alerted_before, queue_at

ALEMBIC_INI = Path(__file__).resolve().parents[2] / "api" / "alembic.ini"


def _migrated_session_factory(db_url: str) -> tuple[sessionmaker, object]:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    engine = make_engine(db_url)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False), engine


@pytest.fixture()
def alerts_env(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("PRIYA_PASSWORD", secrets.token_urlsafe(12))
    monkeypatch.setenv("ADMIN_PASSWORD", secrets.token_urlsafe(12))

    db_url = f"sqlite:///{tmp_path / 'alerts.db'}"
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


def _ts(day: int, hour: int) -> datetime:
    return (DAY_1 + pd.Timedelta(days=day - 1, hours=hour)).to_pydatetime()


def _seed_dataset(
    db: Session,
    score_rows: list[tuple[datetime, str, float]],
    *,
    level: int = 3,
    model: str = "mulegraph",
    n_days: int = 45,
) -> None:
    start = DAY_1
    end = DAY_1 + pd.Timedelta(days=n_days)
    db.add(
        DatasetRow(
            level=level,
            seed=42,
            active=True,
            n_accounts=len({acc for _, acc, _ in score_rows}),
            n_payments=0,
            n_rings=0,
            start_ts=str(start),
            end_ts=str(end),
        )
    )
    account_ids = sorted({acc for _, acc, _ in score_rows})
    for idx, account_id in enumerate(account_ids):
        db.add(
            AccountRow(
                level=level,
                account_id=account_id,
                bank_id=f"BANK_{chr(ord('A') + (idx % 4))}",
                persona="student" if idx % 2 == 0 else "salaried",
                opened_at=DAY_1.to_pydatetime(),
                initial_balance_paise=100_000,
            )
        )
    for checkpoint_ts, account_id, score in score_rows:
        db.add(
            ScoreRow(
                level=level,
                model=model,
                checkpoint_ts=checkpoint_ts,
                account_id=account_id,
                score=score,
            )
        )
    db.commit()


def test_alerts_match_queue_at_exactly(alerts_env) -> None:
    client, SessionFactory, headers = alerts_env

    # Seed 65 accounts on day 33 and day 34 with ties and intra-day peaks so budget=50 is tested.
    accounts = [f"A{i:06d}" for i in range(65)]
    rows: list[tuple[datetime, str, float]] = []
    # Day 33: first 50 enter day 33's final queue (last 15 do not).
    for i, acc in enumerate(accounts):
        rows.append((_ts(33, 24), acc, round(0.95 - i * 0.01, 4)))
    # Day 34 at 10:00 and 12:00: some accounts peak at 10:00 and drop at 12:00, plus ties.
    for i, acc in enumerate(accounts):
        s10 = 0.80 if i in (50, 51, 52) else round(0.75 - i * 0.005, 4)
        s12 = 0.10 if i == 50 else round(0.74 - i * 0.005, 4)
        rows.append((_ts(34, 10), acc, s10))
        rows.append((_ts(34, 12), acc, s12))
    rows.append((_ts(34, 24), accounts[55], 0.99))  # after 12:00 checkpoint

    with SessionFactory() as db:
        _seed_dataset(db, rows)
        db.add(
            ExplanationRow(
                level=3,
                model="mulegraph",
                checkpoint_ts=_ts(34, 10),
                account_id=accounts[50],
                factors=[{"feature": "f1", "value": 1.0, "shap": 0.4}],
                text="Sudden spike in pass-through inflows",
            )
        )
        db.commit()

    checkpoint_str = _ts(34, 12).isoformat()
    res = client.get(f"/alerts?day=34&model=mulegraph&at={checkpoint_str}", headers=headers)
    assert res.status_code == 200
    body = res.json()

    df = pd.DataFrame(rows, columns=["checkpoint_ts", "account_id", "score"])
    checkpoint = pd.Timestamp(checkpoint_str)
    expected = queue_at(
        checkpoint,
        df,
        already_alerted=alerted_before(checkpoint, df, budget=50),
        closed=set(),
        budget=50,
    )

    assert body["day"] == 34
    assert body["at"] == checkpoint_str
    assert [item["account_id"] for item in body["items"]] == list(expected.index)
    assert [item["rank"] for item in body["items"]] == list(range(1, len(expected) + 1))
    assert [item["score"] for item in body["items"]] == pytest.approx(list(expected.values))
    # Account 50 peaked at 10:00 and still carries its explanation at 12:00.
    top_item = body["items"][0]
    assert top_item["account_id"] == accounts[50]
    assert top_item["status"] == "NEW"
    assert top_item["top_reason"] == "Sudden spike in pass-through inflows"


def test_account_in_day_final_queue_is_skipped_next_day(alerts_env) -> None:
    client, SessionFactory, headers = alerts_env

    # With 55 accounts scored on day 34 and 35, top 50 on day 34 must not reappear on day 35.
    accounts = [f"A{i:06d}" for i in range(55)]
    rows = [(_ts(34, 24), acc, round(0.99 - i * 0.01, 4)) for i, acc in enumerate(accounts)]
    rows += [(_ts(35, 24), acc, round(0.99 - i * 0.01, 4)) for i, acc in enumerate(accounts)]

    with SessionFactory() as db:
        _seed_dataset(db, rows)

    day34 = client.get("/alerts?day=34&model=mulegraph", headers=headers)
    day35 = client.get("/alerts?day=35&model=mulegraph", headers=headers)
    assert day34.status_code == 200
    assert day35.status_code == 200

    day34_ids = [item["account_id"] for item in day34.json()["items"]]
    day35_ids = [item["account_id"] for item in day35.json()["items"]]

    assert day34_ids == accounts[:50]
    assert day35_ids == accounts[50:]
    assert set(day34_ids).isdisjoint(set(day35_ids))


def test_closed_before_day_vs_frozen_from_day_34_queue(alerts_env) -> None:
    client, SessionFactory, headers = alerts_env

    accounts = [f"A{i:06d}" for i in range(53)]
    rows = [(_ts(34, 24), acc, round(0.99 - i * 0.01, 4)) for i, acc in enumerate(accounts)]
    rows += [(_ts(35, 24), acc, round(0.99 - i * 0.01, 4)) for i, acc in enumerate(accounts)]

    day34_start, _ = day_bounds(34)
    with SessionFactory() as db:
        _seed_dataset(db, rows)
        # Closed before day 34 began -> excluded from day 34.
        db.add(
            CaseRow(
                level=3,
                account_id=accounts[0],
                status="FALSE",
                updated_at=(day34_start - pd.Timedelta(hours=1)).to_pydatetime(),
            )
        )
        # Frozen from day 34's queue (during day 34) -> stays in day 34 with FROZEN, gone on day 35.
        db.add(
            CaseRow(
                level=3,
                account_id=accounts[1],
                status="FROZEN",
                updated_at=_ts(34, 15),
            )
        )
        db.commit()

    day34 = client.get("/alerts?day=34&model=mulegraph&at=", headers=headers)
    day35 = client.get("/alerts?day=35&model=mulegraph", headers=headers)
    assert day34.status_code == 200
    assert day35.status_code == 200

    items34 = day34.json()["items"]
    ids34 = [item["account_id"] for item in items34]
    ids35 = [item["account_id"] for item in day35.json()["items"]]

    assert accounts[0] not in ids34
    assert items34[0]["account_id"] == accounts[1]
    assert items34[0]["status"] == "FROZEN"
    assert len(ids34) == 50
    assert accounts[1] not in ids35
    # Account 0 stays excluded on day 35; alerted_before takes no closed list so 50..52 appear.
    assert ids35 == [accounts[50], accounts[51], accounts[52]]


def test_alerts_auth_and_validation(alerts_env) -> None:
    client, SessionFactory, headers = alerts_env

    # Unauthenticated requests return 401.
    assert client.get("/alerts?day=34&model=mulegraph").status_code == 401

    # No active dataset returns 404.
    assert client.get("/alerts?day=34&model=mulegraph", headers=headers).status_code == 404

    with SessionFactory() as db:
        _seed_dataset(db, [(_ts(34, 10), "A000000", 0.5)])

    assert client.get("/alerts?day=34&model=unknown", headers=headers).status_code == 400
    assert client.get("/alerts?day=46&model=mulegraph", headers=headers).status_code == 400
    # Start midnight of day 34 belongs to day 33, so at=2026-07-04T00:00:00 is outside day 34.
    assert (
        client.get(
            "/alerts?day=34&model=mulegraph&at=2026-07-04T00:00:00", headers=headers
        ).status_code
        == 400
    )
    assert (
        client.get("/alerts?day=34&model=mulegraph&at=bad-ts", headers=headers).status_code == 400
    )
