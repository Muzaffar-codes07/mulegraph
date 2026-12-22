"""End-to-end API, auth, loader, case-audit, trace, admin, and replay WebSocket tests."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.websockets import WebSocketDisconnect

from api.app import config as api_config
from api.app import main as api_main
from api.app import replay as api_replay
from api.app.db import Base, get_db
from api.app.loader import load_dataset_into_db
from api.app.models import (
    AccountRow,
    AuditLogRow,
    ExplanationRow,
    PaymentRow,
    ScoreRow,
)
from mulegraph.sim import SimConfig, World


@pytest.fixture()
def api_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Create an isolated in-memory SQLite DB loaded with the toy dataset and sample scores."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    TestingSession = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    Base.metadata.create_all(bind=engine)

    data_dir = tmp_path / "toy_seed42"
    World(SimConfig.for_toy(seed=42, level=3)).run().write(data_dir)

    with TestingSession() as db:
        ds = load_dataset_into_db(db, data_dir, activate=True)
        # Re-load once to prove idempotency (no duplicates)
        count_before = int(db.execute(select(func.count()).select_from(PaymentRow)).scalar_one())
        load_dataset_into_db(db, data_dir, activate=True)
        count_after = int(db.execute(select(func.count()).select_from(PaymentRow)).scalar_one())
        assert count_before == count_after

        # Seed synthetic scores for day 1 so alerts/replay tests run without Muzaffar's model
        acc_ids = list(
            db.execute(
                select(AccountRow.account_id).where(AccountRow.level == 3).limit(5)
            ).scalars()
        )
        start_dt = datetime.fromisoformat(ds.start_ts)
        cp_ts = start_dt + timedelta(days=1, hours=2)
        for rank, aid in enumerate(acc_ids):
            score_val = 0.95 - rank * 0.05
            db.add(
                ScoreRow(
                    level=3,
                    model="mulegraph",
                    checkpoint_ts=cp_ts,
                    account_id=aid,
                    score=score_val,
                )
            )
            db.add(
                ExplanationRow(
                    level=3,
                    model="mulegraph",
                    checkpoint_ts=cp_ts,
                    account_id=aid,
                    factors=[{"feature": "new_senders_24h", "value": 8, "shap": 0.42}],
                    text="Test fixture explanation for alert integration.",
                )
            )
        db.commit()

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setattr(api_config, "JWT_SECRET", "test-secret-key-at-least-32-bytes-long")
    api_main.app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(api_main, "SessionLocal", TestingSession)
    monkeypatch.setattr(api_replay, "SessionLocal", TestingSession)

    try:
        client = TestClient(api_main.app)
        yield client, TestingSession, data_dir
    finally:
        api_main.app.dependency_overrides.clear()


def _login(client: TestClient, username: str, password: str) -> str:
    res = client.post("/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_health_and_datasets(api_env) -> None:
    client, _sf, _dd = api_env
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "level": 3}

    inv_tok = _login(client, "priya", "priya123")
    ds_list = client.get("/datasets", headers=_headers(inv_tok))
    assert ds_list.status_code == 200
    assert len(ds_list.json()) == 1
    assert ds_list.json()[0]["level"] == 3

    summary = client.get("/datasets/summary", headers=_headers(inv_tok))
    assert summary.status_code == 200
    assert summary.json()["n_accounts"] == 200
    assert summary.json()["n_rings"] == 1


def test_auth_roles(api_env) -> None:
    client, _sf, _dd = api_env

    # Unauthenticated access rejected
    assert client.get("/alerts").status_code == 401
    # Invalid password rejected
    assert (
        client.post("/auth/login", json={"username": "priya", "password": "wrong"}).status_code
        == 401
    )

    inv_tok = _login(client, "priya", "priya123")
    adm_tok = _login(client, "admin", "admin123")

    me_inv = client.get("/auth/me", headers=_headers(inv_tok))
    assert me_inv.status_code == 200
    assert me_inv.json()["role"] == "investigator"

    # Investigator blocked from admin endpoints
    assert client.post("/admin/reset", headers=_headers(inv_tok)).status_code == 403
    assert (
        client.post("/admin/level", json={"level": 3}, headers=_headers(inv_tok)).status_code == 403
    )
    assert client.get("/replay/1/reveal", headers=_headers(inv_tok)).status_code == 403

    # Investigator cannot reopen a case
    acc_id = client.get("/accounts?limit=1", headers=_headers(inv_tok)).json()["items"][0][
        "account_id"
    ]
    assert (
        client.post(
            f"/cases/{acc_id}/action", json={"action": "reopen"}, headers=_headers(inv_tok)
        ).status_code
        == 403
    )

    # Admin allowed
    assert client.get("/replay/1/reveal", headers=_headers(adm_tok)).status_code == 200
    assert (
        client.post("/admin/level", json={"level": 3}, headers=_headers(adm_tok)).status_code == 200
    )


def _install_fake_queue(monkeypatch: pytest.MonkeyPatch) -> None:
    mod = ModuleType("mulegraph.queue")

    def queue_at(
        checkpoint: pd.Timestamp,
        scores: pd.DataFrame,
        already_alerted: set[str],
        closed: set[str],
        budget: int = 50,
    ) -> pd.Series:
        day_start = (checkpoint - pd.Timedelta(microseconds=1)).floor("D")
        today = scores[(scores["ts"] > day_start) & (scores["ts"] <= checkpoint)]
        if today.empty:
            return pd.Series(dtype=float)
        best = today.groupby("account_id")["score"].max()
        best = best.drop(labels=list(already_alerted | closed), errors="ignore")
        return best.nlargest(budget)

    mod.queue_at = queue_at  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "mulegraph.queue", mod)


def test_accounts_alerts_and_graph(api_env, monkeypatch: pytest.MonkeyPatch) -> None:
    client, _sf, _dd = api_env
    tok = _login(client, "priya", "priya123")

    accs = client.get("/accounts?limit=10", headers=_headers(tok))
    assert accs.status_code == 200
    assert accs.json()["total"] == 200
    aid = accs.json()["items"][0]["account_id"]

    detail = client.get(f"/accounts/{aid}", headers=_headers(tok))
    assert detail.status_code == 200
    assert detail.json()["account_id"] == aid

    graph = client.get(f"/accounts/{aid}/graph?hops=2", headers=_headers(tok))
    assert graph.status_code == 200
    assert any(n["center"] for n in graph.json()["nodes"])

    pays = client.get("/payments?limit=15", headers=_headers(tok))
    assert pays.status_code == 200
    assert len(pays.json()["items"]) == 15

    # Returns 501 until mulegraph.queue exists
    alerts_unimpl = client.get("/alerts?day=1&model=mulegraph", headers=_headers(tok))
    assert alerts_unimpl.status_code == 501

    _install_fake_queue(monkeypatch)
    alerts = client.get("/alerts?day=1&model=mulegraph", headers=_headers(tok))
    assert alerts.status_code == 200
    assert len(alerts.json()["items"]) == 5


def test_case_actions_audit(api_env) -> None:
    client, sf, _dd = api_env
    inv_tok = _login(client, "priya", "priya123")
    adm_tok = _login(client, "admin", "admin123")

    aid = client.get("/accounts?limit=1", headers=_headers(inv_tok)).json()["items"][0][
        "account_id"
    ]

    r1 = client.post(
        f"/cases/{aid}/action",
        json={"action": "freeze", "note": "Rapid pass-through confirmed"},
        headers=_headers(inv_tok),
    )
    assert r1.status_code == 200
    assert r1.json()["status"] == "FROZEN"

    # Closed cases cannot be flipped to FALSE without an admin reopen
    flip = client.post(
        f"/cases/{aid}/action",
        json={"action": "false_alarm", "note": "Should be rejected"},
        headers=_headers(inv_tok),
    )
    assert flip.status_code == 400

    r2 = client.post(
        f"/cases/{aid}/action",
        json={"action": "note", "note": "Escalated to nodal officer"},
        headers=_headers(inv_tok),
    )
    assert r2.status_code == 200
    assert len(r2.json()["notes"]) == 2

    r3 = client.post(
        f"/cases/{aid}/action",
        json={"action": "reopen", "note": "Cleared after review"},
        headers=_headers(adm_tok),
    )
    assert r3.status_code == 200
    assert r3.json()["status"] == "NEW"

    audit = client.get(f"/cases/{aid}/audit", headers=_headers(inv_tok))
    assert audit.status_code == 200
    actions = [row["action"] for row in audit.json()]
    assert set(actions) == {"freeze", "note", "reopen"}

    with sf() as db:
        cnt = int(db.execute(select(func.count()).select_from(AuditLogRow)).scalar_one())
        assert cnt == 3


def test_trace_respects_as_of_and_freeze_list(api_env, monkeypatch: pytest.MonkeyPatch) -> None:
    import mulegraph.trace as trace_mod

    client, _sf, _dd = api_env
    tok = _login(client, "priya", "priya123")

    comps = client.get("/complaints", headers=_headers(tok))
    assert comps.status_code == 200
    assert len(comps.json()) >= 1
    cid = comps.json()[0]["complaint_id"]
    as_of_expected = pd.Timestamp(comps.json()[0]["reported_at"])

    # Returns 501 until mulegraph.trace.trace exists
    tr_unimpl = client.post(
        "/trace", json={"complaint_id": cid, "rule": "fifo"}, headers=_headers(tok)
    )
    assert tr_unimpl.status_code == 501

    def fake_trace(
        complaint,
        payments_df,
        balances,
        scores=None,
        rule="fifo",
        max_hops=4,
        window=timedelta(days=7),
    ):
        assert payments_df["ts"].le(complaint.reported_at).all() if not payments_df.empty else True
        return SimpleNamespace(
            edges=[
                SimpleNamespace(
                    src=complaint.dst_account,
                    dst=complaint.dst_account,
                    tainted=complaint.amount_paise,
                    hop=1,
                )
            ],
            freeze_list=[
                SimpleNamespace(
                    account_id=complaint.dst_account,
                    bank_id="A",
                    tainted_held=complaint.amount_paise,
                    recoverable=min(
                        complaint.amount_paise, max(0, balances.get(complaint.dst_account, 0))
                    ),
                )
            ],
            lost_to_cashout=0,
            untraced=0,
        )

    monkeypatch.setattr(trace_mod, "trace", fake_trace, raising=False)
    tr = client.post("/trace", json={"complaint_id": cid, "rule": "fifo"}, headers=_headers(tok))
    assert tr.status_code == 200, tr.text
    body = tr.json()
    assert pd.Timestamp(body["as_of"]) == as_of_expected
    assert body["stolen_paise"] > 0
    assert body["lost_to_cashout_paise"] >= 0
    assert body["untraced_paise"] >= 0
    for row in body["freeze_list"]:
        assert 0 <= row["recoverable_paise"] <= row["tainted_held_paise"]

    # CSV export works
    exp = client.get(f"/trace/{body['trace_id']}/export?format=csv", headers=_headers(tok))
    assert exp.status_code == 200
    assert "account_id,bank,tainted_held_paise,recoverable_paise" in exp.text


def test_admin_reset(api_env) -> None:
    client, sf, _dd = api_env
    inv_tok = _login(client, "priya", "priya123")
    adm_tok = _login(client, "admin", "admin123")

    aid = client.get("/accounts?limit=1", headers=_headers(inv_tok)).json()["items"][0][
        "account_id"
    ]
    client.post(f"/cases/{aid}/action", json={"action": "freeze"}, headers=_headers(inv_tok))

    res = client.post("/admin/reset", headers=_headers(adm_tok))
    assert res.status_code == 200
    assert res.json()["cases_deleted"] >= 1
    assert res.json()["audit_deleted"] == 0

    with sf() as db:
        actions = list(db.execute(select(AuditLogRow.action)).scalars())
        assert "freeze" in actions
        assert "admin_reset" in actions

    missing = client.get("/datasets/summary?level=99", headers=_headers(inv_tok))
    assert missing.status_code == 404


def test_replay_ws(api_env, monkeypatch: pytest.MonkeyPatch) -> None:
    _install_fake_queue(monkeypatch)
    client, _sf, _dd = api_env
    tok = _login(client, "priya", "priya123")
    events: list[dict] = []

    # Unauthenticated WebSocket connection must be rejected
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/replay?day=1&speed=0.05") as ws:
            ws.receive_json()

    with client.websocket_connect(f"/ws/replay?day=1&speed=0.05&token={tok}") as ws:
        while True:
            msg = ws.receive_json()
            events.append(msg)
            if msg["type"] == "end":
                break

    types = {e["type"] for e in events}
    assert "clock" in types
    assert "queue" in types
    assert "end" in types

    # Chronological payment timestamps
    pay_ts = [e["ts"] for e in events if e["type"] == "payment"]
    assert pay_ts == sorted(pay_ts)

    # Ground truth must never appear in WebSocket messages
    for e in events:
        assert "role" not in e
        assert "ring_id" not in e
        assert "mules" not in e
