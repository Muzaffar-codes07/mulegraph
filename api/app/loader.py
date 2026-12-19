"""Idempotent loader: imports simulator Parquet datasets and results JSON into PostgreSQL.

Usage:
    python -m api.app.loader --level 3 [--data data/sim/level3_seed42] [--results results]
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import pandas as pd
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from api.app import config
from api.app.auth import seed_default_users
from api.app.db import Base, SessionLocal, engine
from api.app.models import (
    AccountRow,
    AccountTruthRow,
    BankRow,
    ComplaintRow,
    DatasetRow,
    ExplanationRow,
    PaymentRow,
    PaymentTruthRow,
    ResultRow,
    ScoreRow,
)
from mulegraph import io, truth


def _to_py_dt(val: object) -> datetime | None:
    if val is None or pd.isna(val):
        return None
    if isinstance(val, pd.Timestamp):
        return val.to_pydatetime().replace(tzinfo=None)
    if isinstance(val, datetime):
        return val.replace(tzinfo=None)
    return pd.Timestamp(val).to_pydatetime().replace(tzinfo=None)


def load_dataset_into_db(
    db: Session,
    data_dir: Path,
    results_dir: Path | None = None,
    *,
    activate: bool = True,
    chunk_size: int = 5000,
) -> DatasetRow:
    """Idempotently load one simulated dataset folder into the database.

    Re-running for the same level replaces that level's immutable dataset rows cleanly
    without duplicating records or touching investigator cases/audit logs.
    """
    Base.metadata.create_all(bind=db.get_bind())
    seed_default_users(db)

    ds = io.read_dataset(data_dir)
    level = int(ds.meta.level)

    # Clear existing immutable rows for this level so reloads never duplicate data
    for model_cls in (
        ExplanationRow,
        ScoreRow,
        PaymentTruthRow,
        AccountTruthRow,
        ComplaintRow,
        PaymentRow,
        AccountRow,
    ):
        db.execute(delete(model_cls).where(model_cls.level == level))
    db.flush()

    # Ensure banks exist
    existing_banks = set(db.execute(select(BankRow.bank_id)).scalars().all())
    for bank_id in sorted(set(ds.accounts["bank_id"].astype(str).tolist())):
        if bank_id not in existing_banks:
            db.add(BankRow(bank_id=bank_id, name=f"Bank {bank_id}"))
    db.flush()

    # Accounts
    acc_dicts = [
        {
            "level": level,
            "account_id": str(r.account_id),
            "bank_id": str(r.bank_id),
            "persona": str(r.persona),
            "opened_at": _to_py_dt(r.opened_at),
            "initial_balance_paise": int(r.initial_balance_paise),
        }
        for r in ds.accounts.itertuples(index=False)
    ]
    for i in range(0, len(acc_dicts), chunk_size):
        db.bulk_insert_mappings(AccountRow, acc_dicts[i : i + chunk_size])

    # Payments (chunked bulk insert for speed on 1M+ rows)
    pay_df = ds.payments
    for start in range(0, len(pay_df), chunk_size):
        chunk = pay_df.iloc[start : start + chunk_size]
        rows = [
            {
                "level": level,
                "txn_id": int(r.txn_id),
                "ts": _to_py_dt(r.ts),
                "src_account": str(r.src_account),
                "dst_account": str(r.dst_account),
                "amount_paise": int(r.amount_paise),
                "channel": str(r.channel),
                "src_bank": str(r.src_bank),
                "dst_bank": str(r.dst_bank),
            }
            for r in chunk.itertuples(index=False)
        ]
        db.bulk_insert_mappings(PaymentRow, rows)

    # Complaints
    comp_dicts = [
        {
            "level": level,
            "complaint_id": str(r.complaint_id),
            "victim_account": str(r.victim_account),
            "txn_id": int(r.txn_id),
            "amount_paise": int(r.amount_paise),
            "reported_at": _to_py_dt(r.reported_at),
        }
        for r in ds.complaints.itertuples(index=False)
    ]
    for i in range(0, len(comp_dicts), chunk_size):
        db.bulk_insert_mappings(ComplaintRow, comp_dicts[i : i + chunk_size])

    # Optional pipeline outputs: scores.parquet & explanations.parquet
    scores_path = data_dir / io.SCORES.filename
    if scores_path.exists():
        scores_df = io.read_table(data_dir, io.SCORES)
        # Keep top 200 per (model, checkpoint_ts) per 06 Protocol and data
        scores_df = (
            scores_df.sort_values("score", ascending=False)
            .groupby(["model", "checkpoint_ts"], sort=False)
            .head(200)
        )
        s_rows = [
            {
                "level": level,
                "model": str(r.model),
                "checkpoint_ts": _to_py_dt(r.checkpoint_ts),
                "account_id": str(r.account_id),
                "score": float(r.score),
            }
            for r in scores_df.itertuples(index=False)
        ]
        for i in range(0, len(s_rows), chunk_size):
            db.bulk_insert_mappings(ScoreRow, s_rows[i : i + chunk_size])

    exp_path = data_dir / io.EXPLANATIONS.filename
    if exp_path.exists():
        exp_df = io.read_table(data_dir, io.EXPLANATIONS)
        e_rows = [
            {
                "level": level,
                "model": str(r.model),
                "checkpoint_ts": _to_py_dt(r.checkpoint_ts),
                "account_id": str(r.account_id),
                "factors": json.loads(r.factors),
                "text": str(r.text),
            }
            for r in exp_df.itertuples(index=False)
        ]
        for i in range(0, len(e_rows), chunk_size):
            db.bulk_insert_mappings(ExplanationRow, e_rows[i : i + chunk_size])

    # Ground truth (loaded into separate protected tables)
    if (data_dir / truth.ACCOUNTS_TRUTH.filename).exists():
        tr = truth.load_truth(data_dir)
        at_rows = [
            {
                "level": level,
                "account_id": str(r.account_id),
                "role": str(r.role),
                "ring_id": None if pd.isna(r.ring_id) else str(r.ring_id),
                "recruited_at": _to_py_dt(r.recruited_at),
                "first_scam_in_at": _to_py_dt(r.first_scam_in_at),
            }
            for r in tr.accounts.itertuples(index=False)
        ]
        for i in range(0, len(at_rows), chunk_size):
            db.bulk_insert_mappings(AccountTruthRow, at_rows[i : i + chunk_size])

        pt_df = tr.payments
        for start in range(0, len(pt_df), chunk_size):
            chunk = pt_df.iloc[start : start + chunk_size]
            pt_rows = [
                {
                    "level": level,
                    "txn_id": int(r.txn_id),
                    "scam_case_id": None if pd.isna(r.scam_case_id) else str(r.scam_case_id),
                }
                for r in chunk.itertuples(index=False)
            ]
            db.bulk_insert_mappings(PaymentTruthRow, pt_rows)

    # Results JSON files (optional)
    if results_dir is not None and results_dir.exists():
        for res_file in sorted(results_dir.glob("e*.json")):
            body = json.loads(res_file.read_text(encoding="utf-8"))
            exp_id = str(body.get("exp") or res_file.stem)
            res_level = int(body.get("level", level))
            existing_res = db.get(ResultRow, exp_id)
            if existing_res is None:
                db.add(ResultRow(exp_id=exp_id, level=res_level, body=body))
            else:
                existing_res.level = res_level
                existing_res.body = body

    # Upsert dataset registry row
    if activate:
        for row in db.execute(select(DatasetRow)).scalars().all():
            row.active = False

    ds_row = db.get(DatasetRow, level)
    if ds_row is None:
        ds_row = DatasetRow(level=level)
        db.add(ds_row)

    ds_row.seed = int(ds.meta.seed)
    ds_row.loaded_at = datetime.utcnow()
    ds_row.active = activate
    ds_row.n_accounts = int(ds.meta.n_accounts)
    ds_row.n_payments = int(ds.meta.n_payments)
    ds_row.n_rings = int(ds.meta.n_rings)
    ds_row.start_ts = ds.meta.start_ts
    ds_row.end_ts = ds.meta.end_ts

    db.commit()
    db.refresh(ds_row)
    return ds_row


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="api.app.loader", description="Load dataset into PostgreSQL"
    )
    parser.add_argument("--level", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--data", type=Path, default=None)
    parser.add_argument("--results", type=Path, default=config.RESULTS_DIR)
    parser.add_argument("--no-activate", action="store_true")
    args = parser.parse_args(argv)

    data_dir = args.data or (config.DATA_DIR / "sim" / f"level{args.level}_seed{args.seed}")
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        ds_row = load_dataset_into_db(
            db,
            data_dir=data_dir,
            results_dir=args.results,
            activate=not args.no_activate,
        )
        print(
            f"Loaded level {ds_row.level} (seed={ds_row.seed}): "
            f"{ds_row.n_accounts} accounts, {ds_row.n_payments} payments, {ds_row.n_rings} rings"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
