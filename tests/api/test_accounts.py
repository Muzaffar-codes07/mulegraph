"""Tests for GET /accounts/{id} and GET /accounts/{id}/graph (#117)."""

from __future__ import annotations

import json
import secrets
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import insert
from sqlalchemy.orm import Session, sessionmaker

from api.app.auth import create_access_token, seed_default_users
from api.app.db import get_db, make_engine
from api.app.main import app
from api.app.models import (
    AccountRow,
    CaseRow,
    DatasetRow,
    ExplanationRow,
    PaymentRow,
    ScoreRow,
    UserRow,
)
from mulegraph.days import DAY_1

ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = ROOT / "api" / "alembic.ini"
ACCOUNT_FIXTURE = ROOT / "web" / "src" / "api" / "fixtures" / "account.json"
GRAPH_FIXTURE = ROOT / "web" / "src" / "api" / "fixtures" / "account_graph.json"


def _migrated_session_factory(db_url: str) -> tuple[sessionmaker, object]:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    engine = make_engine(db_url)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False), engine


@pytest.fixture()
def accounts_env(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("PRIYA_PASSWORD", secrets.token_urlsafe(12))
    monkeypatch.setenv("ADMIN_PASSWORD", secrets.token_urlsafe(12))

    db_url = f"sqlite:///{tmp_path / 'accounts.db'}"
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


def _ts(day: int, hour: int, minute: int = 0) -> datetime:
    return (DAY_1 + pd.Timedelta(days=day - 1, hours=hour, minutes=minute)).to_pydatetime()


def _seed_base_dataset(db: Session, n_accounts: int, *, level: int = 3) -> None:
    db.add(
        DatasetRow(
            level=level,
            seed=42,
            active=True,
            n_accounts=n_accounts,
            n_payments=0,
            n_rings=0,
            start_ts=str(DAY_1),
            end_ts=str(DAY_1 + pd.Timedelta(days=45)),
        )
    )


def test_account_and_graph_match_fixture_shapes(accounts_env) -> None:
    client, SessionFactory, headers = accounts_env
    account_fixture = json.loads(ACCOUNT_FIXTURE.read_text(encoding="utf-8"))
    graph_fixture = json.loads(GRAPH_FIXTURE.read_text(encoding="utf-8"))

    with SessionFactory() as db:
        _seed_base_dataset(db, 4)
        db.add_all(
            [
                AccountRow(
                    level=3,
                    account_id="A010482",
                    bank_id="C",
                    persona="student",
                    opened_at=_ts(1, 10),
                    initial_balance_paise=1_000_000,
                ),
                AccountRow(
                    level=3,
                    account_id="A008812",
                    bank_id="D",
                    persona="salaried",
                    opened_at=_ts(1, 10),
                    initial_balance_paise=5_000_000,
                ),
                AccountRow(
                    level=3,
                    account_id="A015520",
                    bank_id="F",
                    persona="student",
                    opened_at=_ts(1, 10),
                    initial_balance_paise=200_000,
                ),
                AccountRow(
                    level=3,
                    account_id="A016738",
                    bank_id="B",
                    persona="merchant",
                    opened_at=_ts(1, 10),
                    initial_balance_paise=300_000,
                ),
                PaymentRow(
                    level=3,
                    txn_id=1,
                    ts=_ts(34, 19, 52),
                    src_account="A008812",
                    dst_account="A010482",
                    amount_paise=2_500_000,
                    channel="P2P",
                    src_bank="D",
                    dst_bank="C",
                ),
                PaymentRow(
                    level=3,
                    txn_id=2,
                    ts=_ts(34, 20, 1),
                    src_account="A010482",
                    dst_account="A015520",
                    amount_paise=800_000,
                    channel="P2P",
                    src_bank="C",
                    dst_bank="F",
                ),
                PaymentRow(
                    level=3,
                    txn_id=3,
                    ts=_ts(34, 20, 40),
                    src_account="A015520",
                    dst_account="A016738",
                    amount_paise=500_000,
                    channel="P2M",
                    src_bank="F",
                    dst_bank="B",
                ),
                ScoreRow(
                    level=3,
                    model="mulegraph",
                    checkpoint_ts=_ts(34, 21),
                    account_id="A010482",
                    score=0.97,
                ),
                ScoreRow(
                    level=3,
                    model="mulegraph",
                    checkpoint_ts=_ts(34, 21),
                    account_id="A015520",
                    score=0.94,
                ),
                ExplanationRow(
                    level=3,
                    model="mulegraph",
                    checkpoint_ts=_ts(34, 21),
                    account_id="A010482",
                    factors=[
                        {
                            "text": "Sent 89% of incoming money out within 22 minutes",
                            "feature": "pass_through_24h",
                            "value": 0.89,
                            "shap": 0.42,
                        }
                    ],
                    text="Sent 89% of incoming money out within 22 minutes",
                ),
                CaseRow(level=3, account_id="A010482", status="FROZEN"),
            ]
        )
        db.commit()

    acc_res = client.get("/accounts/A010482", headers=headers)
    assert acc_res.status_code == 200
    acc_body = acc_res.json()

    assert set(acc_body.keys()) == set(account_fixture.keys())
    assert set(acc_body["reasons"][0].keys()) == set(account_fixture["reasons"][0].keys())
    assert set(acc_body["recent_payments"][0].keys()) == set(
        account_fixture["recent_payments"][0].keys()
    )
    assert acc_body["balance_paise"] == 1_000_000 + 2_500_000 - 800_000
    assert acc_body["score"] == pytest.approx(0.97)
    assert acc_body["status"] == "FROZEN"
    assert [p["txn_id"] for p in acc_body["recent_payments"]] == [2, 1]
    assert [p["direction"] for p in acc_body["recent_payments"]] == ["out", "in"]

    graph_res = client.get("/accounts/A010482/graph?hops=2", headers=headers)
    assert graph_res.status_code == 200
    graph_body = graph_res.json()

    assert set(graph_body.keys()) == set(graph_fixture.keys())
    assert set(graph_body["nodes"][0].keys()) == set(graph_fixture["nodes"][0].keys())
    assert set(graph_body["edges"][0].keys()) == set(graph_fixture["edges"][0].keys())
    assert {n["id"] for n in graph_body["nodes"]} == {
        "A010482",
        "A008812",
        "A015520",
        "A016738",
    }
    centers = [n["id"] for n in graph_body["nodes"] if n["center"]]
    assert centers == ["A010482"]


def test_account_respects_at_timestamp_and_defaults(accounts_env) -> None:
    client, SessionFactory, headers = accounts_env

    with SessionFactory() as db:
        _seed_base_dataset(db, 2)
        db.add_all(
            [
                AccountRow(
                    level=3,
                    account_id="A000001",
                    bank_id="A",
                    persona="salaried",
                    opened_at=_ts(1, 9),
                    initial_balance_paise=500_000,
                ),
                AccountRow(
                    level=3,
                    account_id="A000002",
                    bank_id="B",
                    persona="student",
                    opened_at=_ts(1, 9),
                    initial_balance_paise=100_000,
                ),
                PaymentRow(
                    level=3,
                    txn_id=10,
                    ts=_ts(34, 10),
                    src_account="A000002",
                    dst_account="A000001",
                    amount_paise=250_000,
                    channel="P2P",
                    src_bank="B",
                    dst_bank="A",
                ),
                PaymentRow(
                    level=3,
                    txn_id=11,
                    ts=_ts(34, 16),
                    src_account="A000001",
                    dst_account="A000002",
                    amount_paise=100_000,
                    channel="P2P",
                    src_bank="A",
                    dst_bank="B",
                ),
                ScoreRow(
                    level=3,
                    model="mulegraph",
                    checkpoint_ts=_ts(34, 12),
                    account_id="A000001",
                    score=0.45,
                ),
                ScoreRow(
                    level=3,
                    model="mulegraph",
                    checkpoint_ts=_ts(34, 18),
                    account_id="A000001",
                    score=0.91,
                ),
            ]
        )
        db.commit()

    early_at = _ts(34, 12).isoformat()
    res = client.get(f"/accounts/A000001?at={early_at}", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["balance_paise"] == 750_000
    assert body["score"] == pytest.approx(0.45)
    assert body["status"] == "NEW"
    assert [p["txn_id"] for p in body["recent_payments"]] == [10]


def test_graph_respects_at_timestamp_for_edges_and_scores(accounts_env) -> None:
    client, SessionFactory, headers = accounts_env

    with SessionFactory() as db:
        _seed_base_dataset(db, 4)
        db.add_all(
            [
                AccountRow(
                    level=3,
                    account_id=aid,
                    bank_id="A",
                    persona="student",
                    opened_at=_ts(1, 0),
                    initial_balance_paise=100_000,
                )
                for aid in ("A000001", "A000002", "A000003", "A000004")
            ]
        )
        db.add_all(
            [
                # Before cutoff: A000001 -> A000002 (100,000) and A000002 -> A000003 (50,000).
                PaymentRow(
                    level=3,
                    txn_id=1,
                    ts=_ts(34, 10),
                    src_account="A000001",
                    dst_account="A000002",
                    amount_paise=100_000,
                    channel="P2P",
                    src_bank="A",
                    dst_bank="A",
                ),
                PaymentRow(
                    level=3,
                    txn_id=2,
                    ts=_ts(34, 11),
                    src_account="A000002",
                    dst_account="A000003",
                    amount_paise=50_000,
                    channel="P2P",
                    src_bank="A",
                    dst_bank="A",
                ),
                # After cutoff: extra A000001 -> A000002 payment and A000002 -> A000004 edge.
                PaymentRow(
                    level=3,
                    txn_id=3,
                    ts=_ts(34, 14),
                    src_account="A000001",
                    dst_account="A000002",
                    amount_paise=400_000,
                    channel="P2P",
                    src_bank="A",
                    dst_bank="A",
                ),
                PaymentRow(
                    level=3,
                    txn_id=4,
                    ts=_ts(34, 15),
                    src_account="A000002",
                    dst_account="A000004",
                    amount_paise=300_000,
                    channel="P2P",
                    src_bank="A",
                    dst_bank="A",
                ),
                ScoreRow(
                    level=3,
                    model="mulegraph",
                    checkpoint_ts=_ts(34, 12),
                    account_id="A000002",
                    score=0.40,
                ),
                ScoreRow(
                    level=3,
                    model="mulegraph",
                    checkpoint_ts=_ts(34, 16),
                    account_id="A000002",
                    score=0.95,
                ),
            ]
        )
        db.commit()

    early_at = _ts(34, 12).isoformat()
    res = client.get(f"/accounts/A000001/graph?hops=2&at={early_at}", headers=headers)
    assert res.status_code == 200
    body = res.json()

    nodes_by_id = {n["id"]: n for n in body["nodes"]}
    assert set(nodes_by_id) == {"A000001", "A000002", "A000003"}
    assert "A000004" not in nodes_by_id
    assert nodes_by_id["A000002"]["score"] == pytest.approx(0.40)

    edges_by_pair = {(e["src"], e["dst"]): e for e in body["edges"]}
    assert set(edges_by_pair) == {("A000001", "A000002"), ("A000002", "A000003")}
    assert edges_by_pair[("A000001", "A000002")] == {
        "src": "A000001",
        "dst": "A000002",
        "count": 1,
        "amount_paise": 100_000,
        "last_ts": _ts(34, 10).isoformat(),
    }


def test_graph_caps_at_300_nodes_largest_amounts_first(accounts_env) -> None:
    client, SessionFactory, headers = accounts_env

    # Create 1 center + 350 1-hop neighbors with distinct payment amounts.
    n_neighbors = 350
    with SessionFactory() as db:
        _seed_base_dataset(db, n_neighbors + 1)
        acc_rows = [
            {
                "level": 3,
                "account_id": "A000000",
                "bank_id": "A",
                "persona": "student",
                "opened_at": _ts(1, 0),
                "initial_balance_paise": 100_000,
            }
        ]
        pay_rows = []
        for i in range(1, n_neighbors + 1):
            nid = f"A{i:06d}"
            acc_rows.append(
                {
                    "level": 3,
                    "account_id": nid,
                    "bank_id": "B",
                    "persona": "salaried",
                    "opened_at": _ts(1, 0),
                    "initial_balance_paise": 100_000,
                }
            )
            pay_rows.append(
                {
                    "level": 3,
                    "txn_id": i,
                    "ts": _ts(34, 12),
                    "src_account": "A000000",
                    "dst_account": nid,
                    "amount_paise": i * 1_000,
                    "channel": "P2P",
                    "src_bank": "A",
                    "dst_bank": "B",
                }
            )
        db.execute(insert(AccountRow), acc_rows)
        db.execute(insert(PaymentRow), pay_rows)
        db.commit()

    res = client.get("/accounts/A000000/graph?hops=2", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert len(body["nodes"]) == 300
    returned_neighbors = {n["id"] for n in body["nodes"] if not n["center"]}
    expected_top = {f"A{i:06d}" for i in range(n_neighbors - 298, n_neighbors + 1)}
    assert returned_neighbors == expected_top
    assert all(
        e["src"] in returned_neighbors or e["dst"] in returned_neighbors for e in body["edges"]
    )


def test_graph_returns_under_2s_on_level3_scale(accounts_env) -> None:
    client, SessionFactory, headers = accounts_env

    # Seed 20,000 accounts and 60,000 payments (level 3 account scale + multi-hop neighborhood).
    n_accounts = 20_000
    n_payments = 60_000
    with SessionFactory() as db:
        _seed_base_dataset(db, n_accounts)
        acc_rows = [
            {
                "level": 3,
                "account_id": f"A{i:06d}",
                "bank_id": chr(ord("A") + (i % 8)),
                "persona": "student",
                "opened_at": _ts(1, 0),
                "initial_balance_paise": 100_000,
            }
            for i in range(n_accounts)
        ]
        pay_rows = []
        # Connect A000000 to 60 1-hop neighbors and each to 10 2-hop neighbors (> 300 total).
        txn_id = 1
        for h1 in range(1, 61):
            pay_rows.append(
                {
                    "level": 3,
                    "txn_id": txn_id,
                    "ts": _ts(34, 10),
                    "src_account": "A000000",
                    "dst_account": f"A{h1:06d}",
                    "amount_paise": (100 - h1) * 10_000,
                    "channel": "P2P",
                    "src_bank": "A",
                    "dst_bank": "B",
                }
            )
            txn_id += 1
            for h2 in range(10):
                target = 100 + h1 * 10 + h2
                pay_rows.append(
                    {
                        "level": 3,
                        "txn_id": txn_id,
                        "ts": _ts(34, 12),
                        "src_account": f"A{h1:06d}",
                        "dst_account": f"A{target:06d}",
                        "amount_paise": (10_000 + h1 * 100 + h2) * 100,
                        "channel": "P2P",
                        "src_bank": "B",
                        "dst_bank": "C",
                    }
                )
                txn_id += 1

        # Fill the rest of the 60,000 background payments across the 20,000 accounts.
        while txn_id <= n_payments:
            src_idx = 2_000 + (txn_id % 17_999)
            dst_idx = 2_000 + ((txn_id * 7 + 3) % 17_999)
            if src_idx == dst_idx:
                dst_idx += 1
            pay_rows.append(
                {
                    "level": 3,
                    "txn_id": txn_id,
                    "ts": _ts(30 + (txn_id % 5), txn_id % 24),
                    "src_account": f"A{src_idx:06d}",
                    "dst_account": f"A{dst_idx:06d}",
                    "amount_paise": 50_000,
                    "channel": "P2P",
                    "src_bank": "C",
                    "dst_bank": "D",
                }
            )
            txn_id += 1

        for start in range(0, len(acc_rows), 5000):
            db.execute(insert(AccountRow), acc_rows[start : start + 5000])
        for start in range(0, len(pay_rows), 5000):
            db.execute(insert(PaymentRow), pay_rows[start : start + 5000])
        db.commit()

    t0 = time.perf_counter()
    res = client.get("/accounts/A000000/graph?hops=2", headers=headers)
    elapsed = time.perf_counter() - t0

    assert res.status_code == 200
    body = res.json()
    assert len(body["nodes"]) == 300
    assert elapsed < 2.0


def test_accounts_auth_and_validation(accounts_env) -> None:
    client, SessionFactory, headers = accounts_env

    assert client.get("/accounts/A000001").status_code == 401
    assert client.get("/accounts/A000001/graph").status_code == 401

    assert client.get("/accounts/A000001", headers=headers).status_code == 404
    assert client.get("/accounts/A000001/graph", headers=headers).status_code == 404

    with SessionFactory() as db:
        _seed_base_dataset(db, 1)
        db.add(
            AccountRow(
                level=3,
                account_id="A000001",
                bank_id="A",
                persona="student",
                opened_at=_ts(1, 0),
                initial_balance_paise=0,
            )
        )
        db.commit()

    assert client.get("/accounts/A999999", headers=headers).status_code == 404
    assert client.get("/accounts/A999999/graph", headers=headers).status_code == 404
    assert client.get("/accounts/A000001?model=unknown", headers=headers).status_code == 400
    assert client.get("/accounts/A000001?at=bad-ts", headers=headers).status_code == 400
    assert client.get("/accounts/A000001?at=now", headers=headers).status_code == 400
    assert (
        client.get("/accounts/A000001?at=2026-07-04T12:00:00Z", headers=headers).status_code == 400
    )
    assert client.get("/accounts/A000001/graph?hops=0", headers=headers).status_code == 400
    assert client.get("/accounts/A000001/graph?hops=5", headers=headers).status_code == 400


def test_account_five_factors_return_five_distinct_sentences(accounts_env) -> None:
    client, SessionFactory, headers = accounts_env

    with SessionFactory() as db:
        _seed_base_dataset(db, 1)
        db.add(
            AccountRow(
                level=3,
                account_id="A010482",
                bank_id="C",
                persona="student",
                opened_at=_ts(1, 10),
                initial_balance_paise=100_000,
            )
        )
        db.add(
            ExplanationRow(
                level=3,
                model="mulegraph",
                checkpoint_ts=_ts(34, 21),
                account_id="A010482",
                factors=[
                    {"feature": "pass_through_24h", "value": 0.89, "shap": 0.42},
                    {"feature": "new_senders_24h", "value": 6.0, "shap": 0.31},
                    {"feature": "network_pattern", "value": 0.0, "shap": 0.24},
                    {"feature": "cross_bank_share_7d", "value": 0.67, "shap": 0.12},
                    {"feature": "night_share_7d", "value": 0.0, "shap": -0.05},
                ],
                text="Sent 89% of incoming money out in the last 24 hours",
            )
        )
        db.commit()

    res = client.get("/accounts/A010482", headers=headers)
    assert res.status_code == 200
    reasons = res.json()["reasons"]
    assert len(reasons) == 5
    texts = [r["text"] for r in reasons]
    assert all(texts)
    assert len(set(texts)) == 5
    assert texts == [
        "Sent 89% of incoming money out in the last 24 hours",
        "Received money from 6 new senders in the last 24 hours",
        "Connected to accounts that behave like mules",
        "67% of counterparties are at other banks",
        "No payments between midnight and 5 am",
    ]
