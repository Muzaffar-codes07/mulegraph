"""Tests for POST /trace and GET /trace/{trace_id}/export (#64)."""

from __future__ import annotations

import csv
import io
import json
import re
import secrets
import time
import zlib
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
from api.app.loader import load_dataset_into_db
from api.app.main import app
from api.app.models import AccountRow, ComplaintRow, DatasetRow, PaymentRow, UserRow
from api.app.routers.trace import _TRACE_CACHE
from mulegraph import io as tables
from mulegraph.days import DAY_1
from mulegraph.sim import SimConfig, World
from mulegraph.trace import Complaint, trace

ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = ROOT / "api" / "alembic.ini"
TRACE_FIXTURE = ROOT / "web" / "src" / "api" / "fixtures" / "trace.json"


def _migrated_session_factory(db_url: str) -> tuple[sessionmaker, object]:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    engine = make_engine(db_url)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False), engine


def _pdf_text_and_objects(pdf_bytes: bytes) -> bytes:
    """Return raw PDF bytes concatenated with any FlateDecode streams decompressed."""
    parts = [pdf_bytes]
    for stream in re.findall(rb"stream\r?\n(.*?)\r?\nendstream", pdf_bytes, flags=re.S):
        try:
            parts.append(zlib.decompress(stream))
        except zlib.error:
            pass
    return b"\n".join(parts)


@pytest.fixture()
def trace_env(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("PRIYA_PASSWORD", secrets.token_urlsafe(12))
    monkeypatch.setenv("ADMIN_PASSWORD", secrets.token_urlsafe(12))

    db_url = f"sqlite:///{tmp_path / 'trace.db'}"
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

    _TRACE_CACHE.clear()
    try:
        client = TestClient(app)
        headers = {"Authorization": f"Bearer {token}"}
        yield client, SessionFactory, headers
    finally:
        _TRACE_CACHE.clear()
        app.dependency_overrides.clear()
        engine.dispose()


def _ts(day: int, hour: int, minute: int = 0) -> datetime:
    return (DAY_1 + pd.Timedelta(days=day - 1, hours=hour, minutes=minute)).to_pydatetime()


def _seed_trace_case(db: Session) -> tuple[pd.DataFrame, pd.Series, Complaint]:
    db.add(
        DatasetRow(
            level=3,
            seed=42,
            active=True,
            n_accounts=8,
            n_payments=8,
            n_rings=1,
            start_ts=str(DAY_1),
            end_ts=str(DAY_1 + pd.Timedelta(days=45)),
        )
    )
    accounts = [
        ("A008812", "D", "elderly", 6_000_000),
        ("A010482", "C", "student", 100_000),
        ("A015520", "F", "student", 0),
        ("A009114", "B", "salaried", 50_000),
        ("A019002", "A", "merchant", 0),
        ("A012000", "E", "salaried", 900_000),
        ("CASH_C", "C", "cash_sink", 0),
        ("CASH_B", "B", "cash_sink", 0),
    ]
    for aid, bank, persona, init_bal in accounts:
        db.add(
            AccountRow(
                level=3,
                account_id=aid,
                bank_id=bank,
                persona=persona,
                opened_at=_ts(1, 0),
                initial_balance_paise=init_bal,
            )
        )

    raw_payments = [
        (1, _ts(34, 10, 0), "A008812", "A010482", 5_000_000, "P2P", "D", "C"),
        (2, _ts(34, 10, 20), "A010482", "A015520", 3_000_000, "P2P", "C", "F"),
        (3, _ts(34, 10, 30), "A010482", "A009114", 2_000_000, "P2P", "C", "B"),
        (4, _ts(34, 11, 0), "A012000", "A015520", 500_000, "P2P", "E", "F"),
        (5, _ts(34, 11, 10), "A015520", "CASH_C", 1_000_000, "ATM_CASHOUT", "F", "C"),
        (6, _ts(34, 11, 30), "A009114", "A019002", 400_000, "P2M", "B", "A"),
        # After reported_at (13:00): must not appear in trace.
        (7, _ts(34, 14, 0), "A009114", "CASH_B", 1_000_000, "ATM_CASHOUT", "B", "B"),
    ]
    for txn_id, ts, src, dst, amt, channel, src_bank, dst_bank in raw_payments:
        db.add(
            PaymentRow(
                level=3,
                txn_id=txn_id,
                ts=ts,
                src_account=src,
                dst_account=dst,
                amount_paise=amt,
                channel=channel,
                src_bank=src_bank,
                dst_bank=dst_bank,
            )
        )
    db.add(
        ComplaintRow(
            level=3,
            complaint_id="C0221",
            victim_account="A008812",
            txn_id=1,
            amount_paise=5_000_000,
            reported_at=_ts(34, 13, 0),
        )
    )
    db.commit()

    payments_df = pd.DataFrame(
        raw_payments,
        columns=[
            "txn_id",
            "ts",
            "src_account",
            "dst_account",
            "amount_paise",
            "channel",
            "src_bank",
            "dst_bank",
        ],
    )
    payments_df["ts"] = pd.to_datetime(payments_df["ts"])
    reported_at = pd.Timestamp(_ts(34, 13, 0))
    past = payments_df[payments_df["ts"] <= reported_at]
    balances = pd.Series({aid: bal for aid, _, _, bal in accounts}, dtype="int64")
    balances = balances.add(past.groupby("dst_account")["amount_paise"].sum(), fill_value=0)
    balances = balances.sub(past.groupby("src_account")["amount_paise"].sum(), fill_value=0)
    complaint = Complaint("A010482", pd.Timestamp(_ts(34, 10, 0)), 5_000_000, reported_at)
    return payments_df, balances.astype("int64"), complaint


@pytest.mark.parametrize("rule", ["fifo", "proportional"])
def test_trace_matches_engine_exactly_and_fixture_shape(trace_env, rule: str) -> None:
    client, SessionFactory, headers = trace_env
    fixture = json.loads(TRACE_FIXTURE.read_text(encoding="utf-8"))

    with SessionFactory() as db:
        payments_df, balances, complaint = _seed_trace_case(db)

    res = client.post("/trace", json={"complaint_id": "C0221", "rule": rule}, headers=headers)
    assert res.status_code == 200
    body = res.json()

    expected = trace(complaint, payments_df, balances, rule=rule)

    assert set(body.keys()) == set(fixture.keys())
    assert set(body["nodes"][0].keys()) == set(fixture["nodes"][0].keys())
    assert set(body["links"][0].keys()) == set(fixture["links"][0].keys())
    assert set(body["freeze_list"][0].keys()) == set(fixture["freeze_list"][0].keys())

    assert body["trace_id"] == f"TRC-C0221-{rule.upper()}"
    assert body["as_of"] == _ts(34, 13, 0).isoformat()
    assert body["stolen_paise"] == 5_000_000
    assert body["lost_to_cashout_paise"] == expected.lost_to_cashout
    assert body["untraced_paise"] == expected.untraced

    expected_freeze = [
        {
            "account_id": str(r.account_id),
            "bank": str(r.bank_id),
            "tainted_held_paise": int(r.tainted_held),
            "recoverable_paise": int(r.recoverable),
        }
        for r in expected.freeze_list.itertuples(index=False)
    ]
    assert body["freeze_list"] == expected_freeze

    # Victim is hop 0, first mule is hop 1, and engine edges shift by +1.
    hops_by_id = {n["id"]: n["hop"] for n in body["nodes"]}
    assert hops_by_id["A008812"] == 0
    assert hops_by_id["A010482"] == 1
    assert hops_by_id["A015520"] == 2
    assert hops_by_id["A019002"] == 3
    assert "CASH_B" not in hops_by_id  # happened after reported_at
    assert any(
        lk == {"source": "A008812", "target": "A010482", "amount_paise": 5_000_000}
        for lk in body["links"]
    )
    expected_non_victim_links = {
        (str(src), str(dst)): int(amt)
        for (src, dst), amt in expected.edges.groupby(["src", "dst"], sort=False)["tainted"]
        .sum()
        .items()
    }
    actual_non_victim_links = {
        (lk["source"], lk["target"]): lk["amount_paise"]
        for lk in body["links"]
        if not (lk["source"] == "A008812" and lk["target"] == "A010482")
    }
    assert actual_non_victim_links == expected_non_victim_links
    labels_by_id = {n["id"]: n["label"] for n in body["nodes"]}
    assert labels_by_id["CASH_C"] == "ATM cash-out (Bank C)"
    assert labels_by_id["A019002"] == "Shop A019002 (Bank A)"


def test_trace_csv_export_and_auth_validation(trace_env) -> None:
    client, SessionFactory, headers = trace_env

    assert client.post("/trace", json={"complaint_id": "C0221", "rule": "fifo"}).status_code == 401
    assert client.get("/trace/TRC-C0221-FIFO/export?format=csv").status_code == 401
    assert (
        client.post(
            "/trace", json={"complaint_id": "C0221", "rule": "fifo"}, headers=headers
        ).status_code
        == 404
    )

    with SessionFactory() as db:
        _seed_trace_case(db)

    assert (
        client.post(
            "/trace", json={"complaint_id": "C9999", "rule": "fifo"}, headers=headers
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/trace", json={"complaint_id": "C0221", "rule": "invalid"}, headers=headers
        ).status_code
        == 422
    )

    traced = client.post(
        "/trace", json={"complaint_id": "C0221", "rule": "fifo"}, headers=headers
    ).json()
    trace_id = traced["trace_id"]

    csv_res = client.get(f"/trace/{trace_id}/export?format=csv", headers=headers)
    assert csv_res.status_code == 200
    assert csv_res.headers["content-type"].startswith("text/csv")
    assert f"{trace_id}.csv" in csv_res.headers["content-disposition"]

    rows = list(csv.DictReader(io.StringIO(csv_res.text)))
    assert [
        {
            "account_id": r["account_id"],
            "bank": r["bank"],
            "tainted_held_paise": int(r["tainted_held_paise"]),
            "recoverable_paise": int(r["recoverable_paise"]),
        }
        for r in rows
    ] == traced["freeze_list"]

    pdf_res = client.get(f"/trace/{trace_id}/export?format=pdf", headers=headers)
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"].startswith("application/pdf")
    assert f"{trace_id}.pdf" in pdf_res.headers["content-disposition"]
    assert pdf_res.content.startswith(b"%PDF-")
    assert b"%%EOF" in pdf_res.content[-64:]
    pdf_decoded = _pdf_text_and_objects(pdf_res.content)
    assert b"/Type /Pages" in pdf_decoded
    assert b"/Count 1" in pdf_decoded

    assert client.get(f"/trace/{trace_id}/export?format=pdf").status_code == 401
    assert client.get("/trace/TRC-UNKNOWN/export?format=pdf", headers=headers).status_code == 404
    assert client.get(f"/trace/{trace_id}/export?format=json", headers=headers).status_code == 400
    assert client.get("/trace/TRC-UNKNOWN/export?format=csv", headers=headers).status_code == 404


def test_trace_export_is_scoped_to_active_level(trace_env) -> None:
    client, SessionFactory, headers = trace_env

    with SessionFactory() as db:
        _seed_trace_case(db)
        db.add(
            DatasetRow(
                level=1,
                seed=42,
                active=False,
                n_accounts=2,
                n_payments=1,
                n_rings=1,
                start_ts=str(DAY_1),
                end_ts=str(DAY_1 + pd.Timedelta(days=45)),
            )
        )
        db.add_all(
            [
                AccountRow(
                    level=1,
                    account_id="A000101",
                    bank_id="A",
                    persona="elderly",
                    opened_at=_ts(1, 0),
                    initial_balance_paise=2_000_000,
                ),
                AccountRow(
                    level=1,
                    account_id="A000102",
                    bank_id="G",
                    persona="student",
                    opened_at=_ts(1, 0),
                    initial_balance_paise=0,
                ),
                PaymentRow(
                    level=1,
                    txn_id=10,
                    ts=_ts(34, 10, 0),
                    src_account="A000101",
                    dst_account="A000102",
                    amount_paise=1_000_000,
                    channel="P2P",
                    src_bank="A",
                    # Intentionally differs from AccountRow.bank_id ("G") to verify the join.
                    dst_bank="B",
                ),
                ComplaintRow(
                    level=1,
                    complaint_id="C0221",
                    victim_account="A000101",
                    txn_id=10,
                    amount_paise=1_000_000,
                    reported_at=_ts(34, 12, 0),
                ),
            ]
        )
        db.commit()

    r_l3 = client.post("/trace", json={"complaint_id": "C0221", "rule": "fifo"}, headers=headers)
    assert r_l3.status_code == 200
    assert client.get("/trace/TRC-C0221-FIFO/export?format=csv", headers=headers).status_code == 200

    with SessionFactory() as db:
        db.get(DatasetRow, 3).active = False
        db.get(DatasetRow, 1).active = True
        db.commit()

    # Level 3's cached trace must not leak when level 1 is active.
    assert client.get("/trace/TRC-C0221-FIFO/export?format=csv", headers=headers).status_code == 404
    assert client.get("/trace/TRC-C0221-FIFO/export?format=pdf", headers=headers).status_code == 404

    r_l1 = client.post("/trace", json={"complaint_id": "C0221", "rule": "fifo"}, headers=headers)
    assert r_l1.status_code == 200
    assert r_l1.json()["freeze_list"] == [
        {
            "account_id": "A000102",
            "bank": "G",
            "tainted_held_paise": 1_000_000,
            "recoverable_paise": 1_000_000,
        }
    ]
    csv_l1 = client.get("/trace/TRC-C0221-FIFO/export?format=csv", headers=headers)
    assert csv_l1.status_code == 200
    rows = list(csv.DictReader(io.StringIO(csv_l1.text)))
    assert [(r["account_id"], r["bank"]) for r in rows] == [("A000102", "G")]
    pdf_l1 = client.get("/trace/TRC-C0221-FIFO/export?format=pdf", headers=headers)
    assert pdf_l1.status_code == 200
    assert pdf_l1.content.startswith(b"%PDF-")
    assert re.search(rb"/Count\s+1\b", _pdf_text_and_objects(pdf_l1.content))


def _add_payments(db: Session, *rows: tuple, level: int = 3) -> None:
    """Payments from (txn_id, ts, from, to, paise)."""
    for txn_id, ts, src, dst, amount in rows:
        db.add(
            PaymentRow(
                level=level,
                txn_id=txn_id,
                ts=ts,
                src_account=src,
                dst_account=dst,
                amount_paise=amount,
                channel="P2P",
                src_bank="A",
                dst_bank="A",
            )
        )
    db.commit()


def test_trace_loads_only_payments_of_accounts_the_money_can_reach(trace_env, monkeypatch) -> None:
    client, SessionFactory, headers = trace_env
    with SessionFactory() as db:
        _seed_trace_case(db)
        _add_payments(
            db,
            (8, _ts(34, 10, 5), "A015520", "A012000", 0),  # before stolen money got to A015520
            (9, _ts(34, 12, 0), "A012000", "A008812", 0),  # so there is none in A012000 either
            (10, _ts(34, 12, 30), "A019002", "A012000", 0),  # a shop ends the trail
            (11, _ts(34, 9, 0), "A012000", "A010482", 0),  # before the scam
            (12, _ts(34, 11, 20), "A012000", "CASH_C", 0),  # a cash machine ends it too
            (13, _ts(34, 14, 0), "A015520", "A012000", 0),  # after the report
            (14, _ts(34, 12, 1), "A015520", "A000102", 0),
            (15, _ts(34, 12, 2), "A000102", "A000103", 0),
            (16, _ts(34, 12, 3), "A000103", "A000104", 0),
            (17, _ts(34, 12, 4), "A000104", "A000105", 0),  # the fifth hop, one too many
            (18, _ts(34, 12, 5), "A000105", "A008812", 0),
        )
        _add_payments(db, (1, _ts(34, 11, 0), "A010482", "A012000", 0), level=1)

    loaded = []

    def recording_trace(complaint, payments, *args, **kwargs):
        loaded.append(sorted(payments["txn_id"]))
        return trace(complaint, payments, *args, **kwargs)

    monkeypatch.setattr("api.app.routers.trace.trace", recording_trace)
    res = client.post("/trace", json={"complaint_id": "C0221"}, headers=headers)
    assert res.status_code == 200
    assert loaded == [[1, 2, 3, 4, 5, 6, 8, 14, 15, 16, 17]]


def test_trace_follows_money_that_arrives_sooner_by_a_longer_way(trace_env) -> None:
    """A010482 pays A009114 at 10:30, but some of the money is there at 10:25, through A015520."""
    client, SessionFactory, headers = trace_env
    with SessionFactory() as db:
        _seed_trace_case(db)
        _add_payments(
            db,
            (12, _ts(34, 10, 25), "A015520", "A009114", 1_000_000),  # 900,000 of it is stolen
            (13, _ts(34, 10, 27), "A009114", "A012000", 500_000),  # its own 150,000 goes first
        )
    res = client.post("/trace", json={"complaint_id": "C0221"}, headers=headers)
    held = {x["account_id"]: x["tainted_held_paise"] for x in res.json()["freeze_list"]}
    assert held["A012000"] == 350_000  # its own 900,000 pays for what it sends at 11:00


def test_trace_counts_payments_in_the_same_second_as_the_money_or_the_report(trace_env) -> None:
    client, SessionFactory, headers = trace_env
    with SessionFactory() as db:
        _seed_trace_case(db)
        _add_payments(
            db,
            (12, _ts(34, 10, 30), "A009114", "A012000", 500_000),  # A009114 is paid at 10:30
            (13, _ts(34, 13, 0), "A012000", "A008812", 600_000),  # the report is at 13:00
        )
    res = client.post("/trace", json={"complaint_id": "C0221"}, headers=headers)
    freeze = {x["account_id"]: x for x in res.json()["freeze_list"]}
    # 450,000 of the 500,000 is stolen, and 150,000 of that is in the payment at 13:00.
    assert freeze["A012000"]["tainted_held_paise"] == 300_000
    assert freeze["A012000"]["recoverable_paise"] == 300_000


def test_trace_gives_the_same_result_as_loading_everything(trace_env, tmp_path: Path) -> None:
    """For every toy complaint, and for many other payments as if someone had reported them."""
    client, SessionFactory, headers = trace_env
    folder = tmp_path / "toy_seed42"
    World(SimConfig.for_level(3, seed=42, toy=True)).run().write(folder)
    payments = tables.read_table(folder, tables.PAYMENTS)
    start = tables.read_table(folder, tables.ACCOUNTS).set_index("account_id")[
        "initial_balance_paise"
    ]

    other = tmp_path / "toy_level1"  # the same account and payment IDs, in the same tables
    World(SimConfig.for_level(1, seed=42, toy=True)).run().write(other)

    with SessionFactory() as db:
        load_dataset_into_db(db, folder)
        load_dataset_into_db(db, other, activate=False)
        toy_complaints = db.query(ComplaintRow).filter(ComplaintRow.level == 3).count()
        loaded = db.query(PaymentRow).filter(PaymentRow.level == 3, PaymentRow.channel == "P2P")
        for p in loaded.order_by(PaymentRow.ts).all()[::20]:
            db.add(
                ComplaintRow(
                    level=3,
                    complaint_id=f"X{p.txn_id}",
                    victim_account=p.src_account,
                    txn_id=p.txn_id,
                    amount_paise=p.amount_paise,
                    reported_at=p.ts + pd.Timedelta(hours=72),
                )
            )
        db.commit()
        rows = db.query(ComplaintRow).filter(ComplaintRow.level == 3).all()
        cases = [(c, db.get(PaymentRow, (3, c.txn_id))) for c in rows]
    assert toy_complaints > 0
    assert len(cases) > toy_complaints + 50

    for row, paid in cases:
        past = payments[payments["ts"] <= row.reported_at]
        balances = start.add(past.groupby("dst_account")["amount_paise"].sum(), fill_value=0)
        balances = balances.sub(past.groupby("src_account")["amount_paise"].sum(), fill_value=0)
        complaint = Complaint(
            paid.dst_account, pd.Timestamp(paid.ts), row.amount_paise, pd.Timestamp(row.reported_at)
        )
        for rule in ("fifo", "proportional"):
            expected = trace(complaint, payments, balances.astype("int64"), rule=rule)
            links = expected.edges.groupby(["src", "dst"])["tainted"].sum().to_dict()
            reported = (row.victim_account, paid.dst_account)
            links[reported] = links.get(reported, 0) + row.amount_paise

            body = client.post(
                "/trace", json={"complaint_id": row.complaint_id, "rule": rule}, headers=headers
            ).json()
            found = {(x["source"], x["target"]): x["amount_paise"] for x in body["links"]}
            assert found == links, (row.complaint_id, rule)
            assert [tuple(x.values()) for x in body["freeze_list"]] == list(
                expected.freeze_list.itertuples(index=False, name=None)
            )
            assert body["lost_to_cashout_paise"] == expected.lost_to_cashout
            assert body["untraced_paise"] == expected.untraced


def test_trace_reported_before_payment_returns_400(trace_env) -> None:
    client, SessionFactory, headers = trace_env
    with SessionFactory() as db:
        _seed_trace_case(db)
        row = db.get(ComplaintRow, (3, "C0221"))
        assert row is not None
        row.reported_at = _ts(34, 9, 0)
        db.commit()

    resp = client.post("/trace", json={"complaint_id": "C0221", "rule": "fifo"}, headers=headers)
    assert resp.status_code == 400


def test_trace_returns_under_3s_on_level3_scale(trace_env) -> None:
    client, SessionFactory, headers = trace_env

    n_accounts = 20_000
    n_payments = 90_000
    with SessionFactory() as db:
        db.add(
            DatasetRow(
                level=3,
                seed=42,
                active=True,
                n_accounts=n_accounts,
                n_payments=n_payments,
                n_rings=70,
                start_ts=str(DAY_1),
                end_ts=str(DAY_1 + pd.Timedelta(days=45)),
            )
        )
        acc_rows = [
            {
                "level": 3,
                "account_id": f"A{i:06d}",
                "bank_id": chr(ord("A") + (i % 8)),
                "persona": "student",
                "opened_at": _ts(1, 0),
                "initial_balance_paise": 5_000_000,
            }
            for i in range(n_accounts)
        ]
        pay_rows = [
            {
                "level": 3,
                "txn_id": 1,
                "ts": _ts(34, 10, 0),
                "src_account": "A000001",
                "dst_account": "A000002",
                "amount_paise": 5_000_000,
                "channel": "P2P",
                "src_bank": "B",
                "dst_bank": "C",
            },
            {
                "level": 3,
                "txn_id": 2,
                "ts": _ts(34, 10, 20),
                "src_account": "A000002",
                "dst_account": "A000003",
                "amount_paise": 7_000_000,
                "channel": "P2P",
                "src_bank": "C",
                "dst_bank": "D",
            },
        ]
        for tid in range(3, n_payments + 1):
            src_idx = 10 + (tid % 19_980)
            dst_idx = 10 + ((tid * 7 + 3) % 19_980)
            if src_idx == dst_idx:
                dst_idx += 1
            pay_rows.append(
                {
                    "level": 3,
                    "txn_id": tid,
                    "ts": _ts(33 + (tid % 2), tid % 24, tid % 60),
                    "src_account": f"A{src_idx:06d}",
                    "dst_account": f"A{dst_idx:06d}",
                    "amount_paise": 25_000,
                    "channel": "P2P",
                    "src_bank": "A",
                    "dst_bank": "B",
                }
            )
        for start in range(0, len(acc_rows), 5000):
            db.execute(insert(AccountRow), acc_rows[start : start + 5000])
        for start in range(0, len(pay_rows), 5000):
            db.execute(insert(PaymentRow), pay_rows[start : start + 5000])
        db.add(
            ComplaintRow(
                level=3,
                complaint_id="C0100",
                victim_account="A000001",
                txn_id=1,
                amount_paise=5_000_000,
                reported_at=_ts(34, 23, 0),
            )
        )
        db.commit()

    t0 = time.perf_counter()
    res = client.post("/trace", json={"complaint_id": "C0100", "rule": "fifo"}, headers=headers)
    elapsed = time.perf_counter() - t0

    assert res.status_code == 200
    assert len(res.json()["freeze_list"]) == 2
    assert elapsed < 3.0


def test_trace_pdf_export_handles_empty_freeze_list(trace_env) -> None:
    client, SessionFactory, headers = trace_env
    with SessionFactory() as db:
        db.add(
            DatasetRow(
                level=3,
                seed=42,
                active=True,
                n_accounts=2,
                n_payments=1,
                n_rings=1,
                start_ts=str(DAY_1),
                end_ts=str(DAY_1 + pd.Timedelta(days=45)),
            )
        )
        db.add_all(
            [
                AccountRow(
                    level=3,
                    account_id="A000001",
                    bank_id="A",
                    persona="elderly",
                    opened_at=_ts(1, 0),
                    initial_balance_paise=1_000_000,
                ),
                AccountRow(
                    level=3,
                    account_id="A000002",
                    bank_id="B",
                    persona="student",
                    opened_at=_ts(1, 0),
                    initial_balance_paise=0,
                ),
                PaymentRow(
                    level=3,
                    txn_id=10,
                    ts=_ts(34, 10, 0),
                    src_account="A000001",
                    dst_account="A000002",
                    amount_paise=500_000,
                    channel="P2P",
                    src_bank="A",
                    dst_bank="B",
                ),
                PaymentRow(
                    level=3,
                    txn_id=11,
                    ts=_ts(34, 10, 5),
                    src_account="A000002",
                    dst_account="CASH_B",
                    amount_paise=500_000,
                    channel="CASH_OUT",
                    src_bank="B",
                    dst_bank="B",
                ),
                ComplaintRow(
                    level=3,
                    complaint_id="C0300",
                    victim_account="A000001",
                    txn_id=10,
                    amount_paise=500_000,
                    reported_at=_ts(34, 12, 0),
                ),
            ]
        )
        db.commit()

    traced = client.post("/trace", json={"complaint_id": "C0300", "rule": "fifo"}, headers=headers)
    assert traced.status_code == 200
    assert traced.json()["freeze_list"] == []

    pdf_res = client.get("/trace/TRC-C0300-FIFO/export?format=pdf", headers=headers)
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"].startswith("application/pdf")
    assert pdf_res.content.startswith(b"%PDF-")
    assert b"/Count 1" in _pdf_text_and_objects(pdf_res.content)
