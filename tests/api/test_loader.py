"""Tests for the idempotent dataset loader (#115)."""

from __future__ import annotations

import json
import secrets
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from api.app.auth import create_access_token, seed_default_users
from api.app.db import get_db, make_engine
from api.app.loader import _read_top_scores, load_dataset_into_db
from api.app.loader import main as loader_main
from api.app.main import app
from api.app.models import (
    AccountRow,
    AccountTruthRow,
    CaseRow,
    ComplaintRow,
    DatasetRow,
    ExplanationRow,
    PaymentRow,
    PaymentTruthRow,
    ResultRow,
    ScoreRow,
    UserRow,
)
from mulegraph import io
from mulegraph.days import DAY_1, day_bounds, day_of
from mulegraph.queue import alerted_before, queue_at
from mulegraph.sim import SimConfig, World

ALEMBIC_INI = Path(__file__).resolve().parents[2] / "api" / "alembic.ini"


def _migrated_session_factory(db_url: str) -> tuple[sessionmaker, object]:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    engine = make_engine(db_url)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False), engine


def _make_toy_dataset(out_dir: Path) -> Path:
    World(SimConfig.for_level(3, seed=42, toy=True)).run().write(out_dir)
    return out_dir


def test_toy_dataset_loads_twice_without_duplicates_and_keeps_window(tmp_path: Path) -> None:
    data_dir = _make_toy_dataset(tmp_path / "toy_seed42")
    db_url = f"sqlite:///{tmp_path / 'loader.db'}"
    Session, engine = _migrated_session_factory(db_url)
    try:
        with Session() as db:
            # Seed a case row to verify reloading immutable data preserves investigator cases.
            db.add(CaseRow(level=3, account_id="A000001", status="FROZEN", notes=["checked"]))
            db.commit()

            first = load_dataset_into_db(db, data_dir)
            second = load_dataset_into_db(db, data_dir)

            assert first.level == 3
            assert second.level == 3
            assert second.active is True

            ds = io.read_dataset(data_dir)
            # Toy is 14 days: test days are 10-14, plus 7 days before = days 3-14.
            cutoff, _ = day_bounds(3, n_days=14)
            expected_payments = ds.payments[ds.payments["ts"] > cutoff]
            kept_txns = set(expected_payments["txn_id"].astype("int64").tolist())
            expected_complaints = ds.complaints[ds.complaints["txn_id"].isin(kept_txns)]

            assert db.scalar(select(func.count()).select_from(DatasetRow)) == 1
            assert db.scalar(select(func.count()).select_from(AccountRow)) == len(ds.accounts)
            assert db.scalar(select(func.count()).select_from(PaymentRow)) == len(expected_payments)
            assert db.scalar(select(func.count()).select_from(ComplaintRow)) == len(
                expected_complaints
            )
            assert db.scalar(select(func.count()).select_from(AccountTruthRow)) == len(ds.accounts)
            assert db.scalar(select(func.count()).select_from(PaymentTruthRow)) == len(
                expected_payments
            )
            assert db.scalar(select(func.count()).select_from(CaseRow)) == 1

            loaded_ts = db.scalars(select(PaymentRow.ts)).all()
            assert loaded_ts
            assert all(day_of(pd.Timestamp(ts), n_days=14) >= 3 for ts in loaded_ts)

            loaded_comp_txns = set(db.scalars(select(ComplaintRow.txn_id)).all())
            assert loaded_comp_txns <= kept_txns

            # Initial balance + loaded payments must equal full-dataset final balance.
            full_in = ds.payments.groupby("dst_account")["amount_paise"].sum()
            full_out = ds.payments.groupby("src_account")["amount_paise"].sum()
            full_end = (
                ds.accounts.set_index("account_id")["initial_balance_paise"]
                .add(full_in, fill_value=0)
                .sub(full_out, fill_value=0)
                .astype("int64")
                .to_dict()
            )
            loaded_pay_rows = db.execute(
                select(PaymentRow.src_account, PaymentRow.dst_account, PaymentRow.amount_paise)
            ).all()
            loaded_bal = {
                row.account_id: int(row.initial_balance_paise)
                for row in db.scalars(select(AccountRow)).all()
            }
            for src, dst, amt in loaded_pay_rows:
                loaded_bal[src] -= int(amt)
                loaded_bal[dst] += int(amt)
            assert loaded_bal == full_end

            # Reloading the active level with --no-activate preserves active=True.
            reloaded = load_dataset_into_db(db, data_dir, activate=False)
            assert reloaded.active is True
    finally:
        engine.dispose()


def test_loader_keeps_top_750_scores_and_matching_explanations(tmp_path: Path) -> None:
    data_dir = _make_toy_dataset(tmp_path / "toy_seed42")
    cp = pd.Timestamp("2026-06-12 23:00:00")
    n_accounts = 800
    account_ids = [f"A{i:06d}" for i in range(1, n_accounts + 1)]
    scores_df = pd.DataFrame(
        {
            "model": ["mulegraph"] * n_accounts + ["rules"] * n_accounts,
            "checkpoint_ts": pd.Series([cp] * (2 * n_accounts), dtype="datetime64[us]"),
            "account_id": account_ids * 2,
            "score": np.array([i / 1000 for i in range(1, n_accounts + 1)] * 2, dtype=np.float32),
        }
    )
    io.write_table(scores_df, data_dir, io.SCORES)

    factors = json.dumps([{"feature": "pass_through_24h", "value": 0.9, "shap": 0.4}])
    exp_df = pd.DataFrame(
        {
            "model": ["mulegraph"] * n_accounts,
            "checkpoint_ts": pd.Series([cp] * n_accounts, dtype="datetime64[us]"),
            "account_id": account_ids,
            "factors": [factors] * n_accounts,
            "text": ["Forwarded funds fast."] * n_accounts,
        }
    )
    io.write_table(exp_df, data_dir, io.EXPLANATIONS)

    db_url = f"sqlite:///{tmp_path / 'scores.db'}"
    Session, engine = _migrated_session_factory(db_url)
    try:
        with Session() as db:
            load_dataset_into_db(db, data_dir)
            # Reload to verify top-750 scores/explanations are idempotent too.
            load_dataset_into_db(db, data_dir)

            assert db.scalar(select(func.count()).select_from(ScoreRow)) == 1500
            mg_accounts = set(
                db.scalars(select(ScoreRow.account_id).where(ScoreRow.model == "mulegraph")).all()
            )
            assert mg_accounts == {f"A{i:06d}" for i in range(51, n_accounts + 1)}

            exp_accounts = set(db.scalars(select(ExplanationRow.account_id)).all())
            assert exp_accounts == mg_accounts
    finally:
        engine.dispose()


def test_loaded_scores_match_queue_at_for_days_34_and_45(tmp_path: Path, monkeypatch) -> None:
    """With 750 scores per checkpoint, GET /alerts matches full-file queue_at even on day 45."""
    monkeypatch.setenv("JWT_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("PRIYA_PASSWORD", secrets.token_urlsafe(12))
    monkeypatch.setenv("ADMIN_PASSWORD", secrets.token_urlsafe(12))

    # Build a synthetic 45-day dataset whose top 200 accounts are identical on days 31..45 so that
    # a cap of 200 would starve day 45 (< 50 alerts), whereas 750 matches full queue_at.
    data_dir = tmp_path / "level3_seed42"
    n_accounts = 800
    account_ids = [f"A{i:06d}" for i in range(1, n_accounts + 1)]
    accounts_df = pd.DataFrame(
        {
            "account_id": account_ids,
            "bank_id": ["A"] * n_accounts,
            "persona": ["student"] * n_accounts,
            "opened_at": pd.Series([DAY_1] * n_accounts, dtype="datetime64[us]"),
            "initial_balance_paise": np.full(n_accounts, 100_000, dtype=np.int64),
        }
    )
    payments_df = pd.DataFrame(
        {
            "txn_id": np.array([1], dtype=np.int64),
            "ts": pd.Series([DAY_1 + pd.Timedelta(days=33, hours=10)], dtype="datetime64[us]"),
            "src_account": ["A000001"],
            "dst_account": ["A000002"],
            "amount_paise": np.array([50_000], dtype=np.int64),
            "channel": ["P2P"],
            "src_bank": ["A"],
            "dst_bank": ["A"],
        }
    )
    complaints_df = pd.DataFrame(
        {
            "complaint_id": pd.Series([], dtype="str"),
            "victim_account": pd.Series([], dtype="str"),
            "txn_id": pd.Series([], dtype="int64"),
            "amount_paise": pd.Series([], dtype="int64"),
            "reported_at": pd.Series([], dtype="datetime64[us]"),
        }
    )
    meta = io.Meta(
        level=3,
        seed=42,
        start_ts=str(DAY_1),
        end_ts=str(DAY_1 + pd.Timedelta(days=45)),
        n_accounts=n_accounts,
        n_payments=1,
        n_rings=0,
        git_commit="test",
    )
    io.write_table(accounts_df, data_dir, io.ACCOUNTS)
    io.write_table(payments_df, data_dir, io.PAYMENTS)
    io.write_table(complaints_df, data_dir, io.COMPLAINTS)
    meta.write(data_dir)

    score_vals = np.array([(n_accounts - i) / 1000.0 for i in range(n_accounts)], dtype=np.float32)
    score_frames = []
    for model_offset, model_name in enumerate(io.MODELS):
        shifted = np.roll(score_vals, model_offset * 10)
        for day in range(31, 46):
            cp = (DAY_1 + pd.Timedelta(days=day - 1, hours=24)).to_pydatetime()
            score_frames.append(
                pd.DataFrame(
                    {
                        "model": [model_name] * n_accounts,
                        "checkpoint_ts": pd.Series([cp] * n_accounts, dtype="datetime64[us]"),
                        "account_id": account_ids,
                        "score": shifted,
                    }
                )
            )
    scores_df = pd.concat(score_frames, ignore_index=True)
    io.write_table(scores_df, data_dir, io.SCORES)

    db_url = f"sqlite:///{tmp_path / 'alerts_750.db'}"
    SessionFactory, engine = _migrated_session_factory(db_url)

    def _override_db():
        db: Session = SessionFactory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    try:
        with SessionFactory() as db:
            seed_default_users(db)
            load_dataset_into_db(db, data_dir)
            user = db.query(UserRow).filter_by(username="priya").one()
            token = create_access_token(user)

        client = TestClient(app)
        headers = {"Authorization": f"Bearer {token}"}

        for model_name in io.MODELS:
            model_scores = scores_df[scores_df["model"] == model_name]
            for day in (34, 45):
                res = client.get(f"/alerts?day={day}&model={model_name}", headers=headers)
                assert res.status_code == 200
                items = res.json()["items"]
                assert len(items) == 50

                _, day_end = day_bounds(day)
                expected = queue_at(
                    day_end,
                    model_scores,
                    already_alerted=alerted_before(day_end, model_scores, budget=50),
                    closed=set(),
                    budget=50,
                )
                assert [it["account_id"] for it in items] == list(expected.index)
                assert [it["score"] for it in items] == pytest.approx(list(expected.values))
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_loader_skips_missing_optional_files_and_loads_results_via_cli(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    sim_root = tmp_path / "data"
    data_dir = _make_toy_dataset(sim_root / "sim" / "toy_seed42")
    results_dir = tmp_path / "results"
    db_url = f"sqlite:///{tmp_path / 'cli.db'}"
    _, engine = _migrated_session_factory(db_url)
    engine.dispose()

    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("DATA_DIR", str(sim_root))
    monkeypatch.setenv("RESULTS_DIR", str(results_dir))

    # First run with missing scores, explanations, and results dir.
    assert loader_main(["--level", "3", "--seed", "42", "--toy"]) == 0
    out = capsys.readouterr().out
    assert "Skipping" in out
    assert "scores.parquet" in out
    assert "explanations.parquet" in out
    assert str(results_dir) in out

    # Now add a results JSON file and run again to verify upsert without duplicates.
    results_dir.mkdir(parents=True)
    e1_payload = {
        "exp": "e1",
        "level": 3,
        "run_id": "run123",
        "rows": [
            {
                "model": "mulegraph",
                "pr_auc": 0.91,
                "caught_24h": 0.85,
                "caught_end": 0.95,
                "delay_median_h": 4.0,
            }
        ],
    }
    (results_dir / "e1.json").write_text(json.dumps(e1_payload), encoding="utf-8")
    assert loader_main(["--data", str(data_dir)]) == 0
    assert loader_main(["--data", str(data_dir)]) == 0

    check_engine = make_engine(db_url)
    try:
        Session = sessionmaker(bind=check_engine)
        with Session() as db:
            rows = db.scalars(select(ResultRow)).all()
            assert len(rows) == 1
            assert rows[0].exp_id == "e1"
            assert rows[0].body["run_id"] == "run123"
    finally:
        check_engine.dispose()


def _write_raw_scores(path: Path, table: pa.Table, *, row_group_size: int | None = None) -> Path:
    pq.write_table(table, path, row_group_size=row_group_size)
    return path


def test_read_top_scores_rejects_nulls_bad_ids_and_duplicates(tmp_path: Path) -> None:
    cp = pd.Timestamp("2026-06-12 23:00:00")
    cp_type = pa.timestamp("us")

    invalid_tables = [
        # null account_id
        pa.table(
            {
                "model": pa.array(["mulegraph"], type=pa.string()),
                "checkpoint_ts": pa.array([cp], type=cp_type),
                "account_id": pa.array([None], type=pa.string()),
                "score": pa.array([0.9], type=pa.float32()),
            }
        ),
        # null checkpoint_ts
        pa.table(
            {
                "model": pa.array(["mulegraph"], type=pa.string()),
                "checkpoint_ts": pa.array([None], type=cp_type),
                "account_id": pa.array(["A000001"], type=pa.string()),
                "score": pa.array([0.9], type=pa.float32()),
            }
        ),
        # null score
        pa.table(
            {
                "model": pa.array(["mulegraph"], type=pa.string()),
                "checkpoint_ts": pa.array([cp], type=cp_type),
                "account_id": pa.array(["A000001"], type=pa.string()),
                "score": pa.array([None], type=pa.float32()),
            }
        ),
        # NaN score
        pa.table(
            {
                "model": pa.array(["mulegraph"], type=pa.string()),
                "checkpoint_ts": pa.array([cp], type=cp_type),
                "account_id": pa.array(["A000001"], type=pa.string()),
                "score": pa.array([float("nan")], type=pa.float32()),
            }
        ),
        # invalid account_id pattern
        pa.table(
            {
                "model": pa.array(["mulegraph"], type=pa.string()),
                "checkpoint_ts": pa.array([cp], type=cp_type),
                "account_id": pa.array(["NOT_AN_ID"], type=pa.string()),
                "score": pa.array([0.9], type=pa.float32()),
            }
        ),
        # invalid model
        pa.table(
            {
                "model": pa.array(["unknown"], type=pa.string()),
                "checkpoint_ts": pa.array([cp], type=cp_type),
                "account_id": pa.array(["A000001"], type=pa.string()),
                "score": pa.array([0.9], type=pa.float32()),
            }
        ),
        # within-row-group duplicate key
        pa.table(
            {
                "model": pa.array(["mulegraph", "mulegraph"], type=pa.string()),
                "checkpoint_ts": pa.array([cp, cp], type=cp_type),
                "account_id": pa.array(["A000001", "A000001"], type=pa.string()),
                "score": pa.array([0.9, 0.8], type=pa.float32()),
            }
        ),
    ]

    for idx, bad_table in enumerate(invalid_tables):
        path = _write_raw_scores(tmp_path / f"bad_{idx}.parquet", bad_table)
        with pytest.raises(io.SchemaError):
            _read_top_scores(path, 750)

    # Cross-row-group duplicate key
    dup_table = pa.table(
        {
            "model": pa.array(["mulegraph", "mulegraph"], type=pa.string()),
            "checkpoint_ts": pa.array([cp, cp], type=cp_type),
            "account_id": pa.array(["A000001", "A000001"], type=pa.string()),
            "score": pa.array([0.9, 0.8], type=pa.float32()),
        }
    )
    dup_path = _write_raw_scores(tmp_path / "cross_rg_dup.parquet", dup_table, row_group_size=1)
    with pytest.raises(io.SchemaError):
        _read_top_scores(dup_path, 750)


def test_read_top_scores_breaks_tied_scores_across_row_groups(tmp_path: Path) -> None:
    cp = pd.Timestamp("2026-06-12 23:00:00")
    n_accounts = 800
    # Reverse ID order split across 2 row groups so both row groups and final merge must tie-break.
    account_ids = [f"A{i:06d}" for i in range(n_accounts, 0, -1)]
    table = pa.table(
        {
            "model": pa.array(["mulegraph"] * n_accounts, type=pa.string()),
            "checkpoint_ts": pa.array([cp] * n_accounts, type=pa.timestamp("us")),
            "account_id": pa.array(account_ids, type=pa.string()),
            "score": pa.array([0.5] * n_accounts, type=pa.float32()),
        }
    )
    scores_path = _write_raw_scores(tmp_path / "tied.parquet", table, row_group_size=400)
    top = _read_top_scores(scores_path, 750)
    assert list(top["account_id"]) == [f"A{i:06d}" for i in range(1, 751)]
