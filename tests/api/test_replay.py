"""Tests for WS /ws/replay (#53 / #103)."""

from __future__ import annotations

import secrets
import time
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker
from starlette.websockets import WebSocketDisconnect

from api.app.auth import create_access_token, seed_default_users
from api.app.db import get_db, make_engine
from api.app.main import app
from api.app.models import (
    AccountRow,
    AccountTruthRow,
    CaseRow,
    DatasetRow,
    ExplanationRow,
    PaymentRow,
    ScoreRow,
    UserRow,
)
from mulegraph.days import DAY_1, day_bounds
from mulegraph.queue import alerted_before, queue_at

ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = ROOT / "api" / "alembic.ini"


def _migrated_session_factory(db_url: str) -> tuple[sessionmaker, object]:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    engine = make_engine(db_url)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False), engine


def _ts(day: int, hour: int, minute: int = 0) -> datetime:
    return (DAY_1 + pd.Timedelta(days=day - 1, hours=hour, minutes=minute)).to_pydatetime()


@pytest.fixture()
def replay_env(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("PRIYA_PASSWORD", secrets.token_urlsafe(12))
    monkeypatch.setenv("ADMIN_PASSWORD", secrets.token_urlsafe(12))

    db_url = f"sqlite:///{tmp_path / 'replay.db'}"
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
        yield client, SessionFactory, token
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _seed_replay_day(db: Session) -> pd.DataFrame:
    db.add(
        DatasetRow(
            level=3,
            seed=42,
            active=True,
            n_accounts=4,
            n_payments=6,
            n_rings=1,
            start_ts=str(DAY_1),
            end_ts=str(DAY_1 + pd.Timedelta(days=45)),
        )
    )
    for aid, bank, persona in [
        ("A000001", "A", "student"),
        ("A000002", "B", "salaried"),
        ("A000003", "C", "elderly"),
        ("A000004", "D", "merchant"),
    ]:
        db.add(
            AccountRow(
                level=3,
                account_id=aid,
                bank_id=bank,
                persona=persona,
                opened_at=_ts(1, 0),
                initial_balance_paise=1_000_000,
            )
        )

    # Seed ground truth so we can assert it is never leaked over WS.
    db.add(
        AccountTruthRow(
            level=3,
            account_id="A000001",
            role="mule_l1",
            ring_id="RING_SECRET_1",
            recruited_at=_ts(33, 12),
            first_scam_in_at=_ts(33, 13),
        )
    )

    # Closed before day 34 begins -> excluded; closed during day 34 -> still shown on day 34.
    db.add_all(
        [
            CaseRow(
                level=3,
                account_id="A000003",
                status="FROZEN",
                notes=[],
                created_at=_ts(33, 20),
                updated_at=_ts(33, 21),
            ),
            CaseRow(
                level=3,
                account_id="A000002",
                status="FALSE",
                notes=[],
                created_at=_ts(34, 2),
                updated_at=_ts(34, 3),
            ),
        ]
    )

    score_rows = [
        (_ts(34, 1, 0), "A000001", 0.91),
        (_ts(34, 1, 0), "A000003", 0.99),  # closed before day 34
        (_ts(34, 2, 0), "A000002", 0.95),  # closed during day 34 -> included
        (_ts(34, 12, 0), "A000001", 0.96),
    ]
    for cp_ts, aid, score in score_rows:
        db.add(
            ScoreRow(
                level=3,
                model="mulegraph",
                checkpoint_ts=cp_ts,
                account_id=aid,
                score=score,
            )
        )

    db.add_all(
        [
            ExplanationRow(
                level=3,
                model="mulegraph",
                checkpoint_ts=_ts(34, 1, 0),
                account_id="A000001",
                factors=[{"feature": "pass_through_24h", "value": 0.9, "shap": 0.4}],
                text="Fast pass-through in 24h.",
            ),
            ExplanationRow(
                level=3,
                model="mulegraph",
                checkpoint_ts=_ts(34, 2, 0),
                account_id="A000002",
                factors=[{"feature": "fan_in_7d", "value": 8.0, "shap": 0.3}],
                text="High fan-in over 7 days.",
            ),
        ]
    )

    # Deliberately insert out of chronological order to test ordering by (ts, txn_id).
    raw_payments = [
        (99, _ts(33, 23, 59), "A000001", "A000004", 10_000),  # day 33 -> excluded
        (104, _ts(34, 5, 10), "A000001", "A000004", 450_000),  # touches A000001 (queued)
        (102, _ts(34, 2, 30), "A000003", "A000004", 20_000),  # touches neither queued account
        (101, _ts(34, 0, 30), "A000002", "A000004", 15_000),  # before hour 1 queue -> touches=False
        (103, _ts(34, 2, 30), "A000004", "A000003", 25_000),  # same minute, higher txn_id
        (105, _ts(34, 24, 0), "A000001", "A000002", 50_000),  # day 34 inclusive midnight
        (106, _ts(35, 0, 1), "A000001", "A000004", 30_000),  # day 35 -> excluded
    ]
    for txn_id, ts, src, dst, amt in raw_payments:
        db.add(
            PaymentRow(
                level=3,
                txn_id=txn_id,
                ts=ts,
                src_account=src,
                dst_account=dst,
                amount_paise=amt,
                channel="P2P",
                src_bank="A",
                dst_bank="B",
            )
        )
    db.commit()

    return pd.DataFrame(
        score_rows,
        columns=["checkpoint_ts", "account_id", "score"],
    )


def test_replay_ws_auth_and_validation(replay_env) -> None:
    client, SessionFactory, token = replay_env

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/replay?day=34&speed=1"):
            pass

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/replay?day=34&speed=1&token=bad.jwt.token"):
            pass

    # No active dataset yet -> rejected
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/ws/replay?day=34&speed=1&token={token}"):
            pass

    with SessionFactory() as db:
        _seed_replay_day(db)

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/ws/replay?day=46&speed=1&token={token}"):
            pass

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/ws/replay?day=34&speed=0&token={token}"):
            pass


def test_replay_ws(replay_env) -> None:
    client, SessionFactory, token = replay_env
    with SessionFactory() as db:
        scores_df = _seed_replay_day(db)

    messages: list[dict[str, object]] = []
    # Start at speed=5 (1 simulated hour = 5 real seconds) to verify real-time speed pacing.
    t_start = time.monotonic()
    with client.websocket_connect(f"/ws/replay?day=34&speed=5&token={token}") as ws:
        while True:
            msg = ws.receive_json()
            messages.append(msg)
            if msg["type"] == "queue":
                t_hour1 = time.monotonic() - t_start
                # Pause right after hour 1 queue and ensure pause holds back the stream.
                ws.send_json({"type": "pause"})
                ws.send_json({"type": "speed", "value": 0.06})
                t_pause_start = time.monotonic()
                time.sleep(0.45)
                ws.send_json({"type": "resume"})
                t_resumed = time.monotonic()
                break

        while True:
            msg = ws.receive_json()
            messages.append(msg)
            if msg["type"] == "end":
                t_end = time.monotonic()
                break

    assert 4.5 <= t_hour1 <= 7.0
    # 23 remaining simulated hours at speed=0.06s/h take ~1.38s after resume.
    assert t_end - t_resumed >= 1.1
    assert t_resumed - t_pause_start >= 0.44

    clocks = [m for m in messages if m["type"] == "clock"]
    payments = [m for m in messages if m["type"] == "payment"]
    queues = [m for m in messages if m["type"] == "queue"]
    assert messages[-1] == {"type": "end"}

    day_start, day_end = day_bounds(34)
    expected_clocks = [
        (day_start.to_pydatetime() + timedelta(minutes=m)).isoformat() for m in range(1, 1441)
    ]
    assert [c["at"] for c in clocks] == expected_clocks

    # Payments belong only to day 34 and arrive in strict (ts, txn_id) order.
    assert [p["txn_id"] for p in payments] == [101, 102, 103, 104, 105]
    assert all(
        day_start.to_pydatetime() < datetime.fromisoformat(str(p["ts"])) <= day_end.to_pydatetime()
        for p in payments
    )
    touches_by_txn = {p["txn_id"]: p["touches_queue"] for p in payments}
    assert touches_by_txn == {
        101: False,
        102: False,
        103: False,
        104: True,
        105: True,
    }

    # Verify all 24 hourly queues match mulegraph.queue.queue_at.
    assert len(queues) == 24
    already = alerted_before(day_end, scores_df, budget=50)
    closed = {"A000003"}
    for hour, q_msg in enumerate(queues, start=1):
        h_end = day_start + pd.Timedelta(hours=hour)
        assert q_msg["at"] == h_end.to_pydatetime().isoformat()
        expected_series = queue_at(h_end, scores_df, already, closed, budget=50)
        assert [it["account_id"] for it in q_msg["items"]] == list(expected_series.index)
        assert [it["score"] for it in q_msg["items"]] == pytest.approx(list(expected_series.values))

    assert queues[0]["items"] == [
        {
            "rank": 1,
            "account_id": "A000001",
            "score": pytest.approx(0.91),
            "top_reason": "Fast pass-through in 24h.",
        }
    ]
    assert [it["account_id"] for it in queues[1]["items"]] == ["A000002", "A000001"]

    # Ensure no ground truth leaked into any payload.
    serialized = str(messages)
    assert "mule_l1" not in serialized
    assert "RING_SECRET_1" not in serialized


def test_replay_ws_caps_payments_at_30_per_second(replay_env) -> None:
    client, SessionFactory, token = replay_env
    with SessionFactory() as db:
        _seed_replay_day(db)
        # Add 240 extra payments in minute 10 of hour 1.
        db.add_all(
            [
                PaymentRow(
                    level=3,
                    txn_id=1000 + idx,
                    ts=_ts(34, 0, 10),
                    src_account="A000003",
                    dst_account="A000004",
                    amount_paise=10_000,
                    channel="P2P",
                    src_bank="C",
                    dst_bank="D",
                )
                for idx in range(240)
            ]
        )
        db.commit()

    payment_times: list[float] = []
    emitted_keys: list[tuple[datetime, int]] = []
    with client.websocket_connect(f"/ws/replay?day=34&speed=0.6&token={token}") as ws:
        while True:
            msg = ws.receive_json()
            if msg["type"] == "payment":
                payment_times.append(time.monotonic())
                emitted_keys.append((datetime.fromisoformat(str(msg["ts"])), int(msg["txn_id"])))
            elif msg["type"] == "queue":
                ws.send_json({"type": "speed", "value": 0.05})
            elif msg["type"] == "end":
                break

    assert 1 <= len(emitted_keys) < 245
    assert emitted_keys == sorted(emitted_keys)
    # Check sliding 1-second windows never exceed 30 payment messages.
    for idx, t0 in enumerate(payment_times):
        in_window = sum(1 for t in payment_times[idx:] if t - t0 < 1.0)
        assert in_window <= 30
