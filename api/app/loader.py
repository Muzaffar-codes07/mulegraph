"""Idempotent loader: imports simulator Parquet datasets and results JSON into PostgreSQL.

Usage:
    python -m api.app.loader --level 3 [--seed 42] [--toy] [--data ...] [--results ...]
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from api.app.db import get_database_url, make_engine
from api.app.models import (
    AccountRow,
    AccountTruthRow,
    ComplaintRow,
    DatasetRow,
    ExplanationRow,
    PaymentRow,
    PaymentTruthRow,
    ResultRow,
    ScoreRow,
)
from mulegraph import io, truth
from mulegraph.days import ONE_DAY, day_bounds
from mulegraph.eval.split import split_days

TOP_SCORES_PER_CHECKPOINT = 750
WINDOW_DAYS_BEFORE_TEST = 7


def _to_py_dt(val: object) -> datetime | None:
    if val is None or pd.isna(val):
        return None
    if isinstance(val, pd.Timestamp):
        return val.to_pydatetime().replace(tzinfo=None)
    if isinstance(val, datetime):
        return val.replace(tzinfo=None)
    return pd.Timestamp(val).to_pydatetime().replace(tzinfo=None)


def _payment_window_cutoff(meta: io.Meta) -> pd.Timestamp:
    """Return exclusive lower timestamp bound covering test days plus 7 days before them."""
    start_ts = pd.Timestamp(meta.start_ts)
    end_ts = pd.Timestamp(meta.end_ts)
    n_days = max(1, round((end_ts - start_ts) / ONE_DAY))
    first_test_day = split_days(n_days)["test"][0]
    first_kept_day = max(1, first_test_day - WINDOW_DAYS_BEFORE_TEST)
    cutoff, _ = day_bounds(first_kept_day, n_days=n_days)
    return cutoff


def _validate_scores_table(table: pa.Table) -> None:
    """Validate non-nulls, allowed values, ID pattern, and within-group uniqueness."""
    for f in io.SCORES.schema:
        if not f.nullable and table[f.name].null_count:
            raise io.SchemaError(f"{io.SCORES.name}.{f.name} has empty values")
    if table.num_rows == 0:
        return
    if pa.types.is_floating(table.schema.field("score").type):
        if pc.any(pc.is_nan(table["score"])).as_py():
            raise io.SchemaError(f"{io.SCORES.name}.score has empty values")

    bad_models = table["model"].filter(pc.invert(pc.is_in(table["model"], pa.array(io.MODELS))))
    if len(bad_models):
        examples = pc.unique(bad_models).to_pylist()[:3]
        raise io.SchemaError(f"{io.SCORES.name}.model must be an allowed value; found {examples}")

    bad_accounts = table["account_id"].filter(
        pc.invert(pc.match_substring_regex(table["account_id"], io.ACCOUNT_ID))
    )
    if len(bad_accounts):
        examples = pc.unique(bad_accounts).to_pylist()[:3]
        raise io.SchemaError(f"{io.SCORES.name}.account_id must be a valid ID; found {examples}")

    key = list(io.SCORES.key)
    if table.group_by(key).aggregate([]).num_rows != table.num_rows:
        raise io.SchemaError(f"{io.SCORES.name} has duplicate rows for {', '.join(key)}")


def _read_top_scores(scores_path: Path, top_n: int) -> pd.DataFrame:
    """Stream scores.parquet one row group at a time to keep only top_n per checkpoint."""
    pf = pq.ParquetFile(scores_path)
    want_names = set(io.SCORES.schema.names)
    got_names = set(pf.schema_arrow.names)
    if missing := sorted(want_names - got_names):
        raise io.SchemaError(f"{io.SCORES.name} is missing columns: {missing}")
    if extra := sorted(got_names - want_names):
        raise io.SchemaError(f"{io.SCORES.name} has unexpected columns: {extra}")
    for want in io.SCORES.schema:
        got = pf.schema_arrow.field(want.name).type
        if got != want.type and not (pa.types.is_large_string(got) and want.type == pa.string()):
            raise io.SchemaError(f"{io.SCORES.name}.{want.name} is {got}, expected {want.type}")

    cast_schema = pa.schema([f.with_nullable(True) for f in io.SCORES.schema])
    parts: list[pd.DataFrame] = []
    for rg in range(pf.num_row_groups):
        table = pf.read_row_group(rg, columns=io.SCORES.schema.names).cast(cast_schema)
        _validate_scores_table(table)
        if table.num_rows == 0:
            continue
        df_rg = table.to_pandas()
        top_rg = (
            df_rg.sort_values(
                ["model", "checkpoint_ts", "score", "account_id"],
                ascending=[True, True, False, True],
                kind="mergesort",
            )
            .groupby(["model", "checkpoint_ts"], sort=False)
            .head(top_n)
        )
        parts.append(top_rg)

    if not parts:
        return pd.DataFrame(columns=io.SCORES.schema.names)
    combined = pd.concat(parts, ignore_index=True)
    key = list(io.SCORES.key)
    if combined.duplicated(subset=key).any():
        raise io.SchemaError(f"{io.SCORES.name} has duplicate rows for {', '.join(key)}")
    return (
        combined.sort_values(
            ["model", "checkpoint_ts", "score", "account_id"],
            ascending=[True, True, False, True],
            kind="mergesort",
        )
        .groupby(["model", "checkpoint_ts"], sort=False)
        .head(top_n)
    )


def _insert_chunks(
    db: Session,
    model: type[object],
    rows: list[dict[str, object]],
    chunk_size: int,
) -> None:
    for start in range(0, len(rows), chunk_size):
        db.execute(insert(model), rows[start : start + chunk_size])


def load_dataset_into_db(
    db: Session,
    data_dir: Path,
    results_dir: Path | None = None,
    *,
    activate: bool = True,
    chunk_size: int = 5000,
) -> DatasetRow:
    """Idempotently load one simulated dataset folder into PostgreSQL.

    Keeps payments from the test days plus the 7 days before them, keeps the top 750
    scores per (model, checkpoint_ts), skips missing optional files with a message, and
    replaces immutable rows for that level without creating duplicates or touching cases.
    """
    data_dir = Path(data_dir)
    ds = io.read_dataset(data_dir)
    level = int(ds.meta.level)

    # Clear existing immutable rows for this level so reloads never duplicate data.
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

    cutoff = _payment_window_cutoff(ds.meta)
    dropped_df = ds.payments[ds.payments["ts"] <= cutoff]
    pay_df = ds.payments[ds.payments["ts"] > cutoff]
    kept_txns = set(pay_df["txn_id"].astype("int64").tolist())

    # Carry balances forward to cutoff so balances + loaded payments equal the full run.
    inflow = dropped_df.groupby("dst_account")["amount_paise"].sum()
    outflow = dropped_df.groupby("src_account")["amount_paise"].sum()
    base_bal = ds.accounts.set_index("account_id")["initial_balance_paise"]
    start_bal = (
        base_bal.add(inflow, fill_value=0).sub(outflow, fill_value=0).astype("int64").to_dict()
    )

    acc_rows = [
        {
            "level": level,
            "account_id": str(r.account_id),
            "bank_id": str(r.bank_id),
            "persona": str(r.persona),
            "opened_at": _to_py_dt(r.opened_at),
            "initial_balance_paise": int(start_bal[str(r.account_id)]),
        }
        for r in ds.accounts.itertuples(index=False)
    ]
    _insert_chunks(db, AccountRow, acc_rows, chunk_size)

    for start in range(0, len(pay_df), chunk_size):
        chunk = pay_df.iloc[start : start + chunk_size]
        pay_rows = [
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
        _insert_chunks(db, PaymentRow, pay_rows, chunk_size)

    comp_df = ds.complaints[ds.complaints["txn_id"].isin(kept_txns)]
    comp_rows = [
        {
            "level": level,
            "complaint_id": str(r.complaint_id),
            "victim_account": str(r.victim_account),
            "txn_id": int(r.txn_id),
            "amount_paise": int(r.amount_paise),
            "reported_at": _to_py_dt(r.reported_at),
        }
        for r in comp_df.itertuples(index=False)
    ]
    _insert_chunks(db, ComplaintRow, comp_rows, chunk_size)

    kept_score_keys: set[tuple[str, datetime, str]] | None = None
    scores_path = data_dir / io.SCORES.filename
    if scores_path.exists():
        top_scores = _read_top_scores(scores_path, TOP_SCORES_PER_CHECKPOINT)
        kept_score_keys = set()
        for start in range(0, len(top_scores), chunk_size):
            chunk = top_scores.iloc[start : start + chunk_size]
            score_rows = []
            for r in chunk.itertuples(index=False):
                cp_dt = _to_py_dt(r.checkpoint_ts)
                model_name = str(r.model)
                account_id = str(r.account_id)
                score_rows.append(
                    {
                        "level": level,
                        "model": model_name,
                        "checkpoint_ts": cp_dt,
                        "account_id": account_id,
                        "score": float(r.score),
                    }
                )
                kept_score_keys.add((model_name, cp_dt, account_id))
            _insert_chunks(db, ScoreRow, score_rows, chunk_size)
    else:
        print(f"Skipping {scores_path}: file does not exist")

    exp_path = data_dir / io.EXPLANATIONS.filename
    if exp_path.exists():
        exp_df = io.read_table(data_dir, io.EXPLANATIONS)
        exp_rows = []
        for r in exp_df.itertuples(index=False):
            cp_dt = _to_py_dt(r.checkpoint_ts)
            key = (str(r.model), cp_dt, str(r.account_id))
            if kept_score_keys is not None and key not in kept_score_keys:
                continue
            exp_rows.append(
                {
                    "level": level,
                    "model": key[0],
                    "checkpoint_ts": cp_dt,
                    "account_id": key[2],
                    "factors": json.loads(r.factors),
                    "text": str(r.text),
                }
            )
        _insert_chunks(db, ExplanationRow, exp_rows, chunk_size)
    else:
        print(f"Skipping {exp_path}: file does not exist")

    truth_path = data_dir / truth.ACCOUNTS_TRUTH.filename
    if truth_path.exists() and (data_dir / truth.PAYMENTS_TRUTH.filename).exists():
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
        _insert_chunks(db, AccountTruthRow, at_rows, chunk_size)

        pt_df = tr.payments[tr.payments["txn_id"].isin(kept_txns)]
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
            _insert_chunks(db, PaymentTruthRow, pt_rows, chunk_size)
    else:
        print(f"Skipping truth tables in {data_dir}: files do not exist")

    if results_dir is None:
        print("Skipping results: no results directory configured")
    elif not Path(results_dir).exists():
        print(f"Skipping {results_dir}: directory does not exist")
    else:
        res_files = sorted(Path(results_dir).glob("e*.json"))
        if not res_files:
            print(f"Skipping {results_dir}: no result files (e*.json) found")
        for res_file in res_files:
            body = json.loads(res_file.read_text(encoding="utf-8"))
            exp_id = str(body.get("exp") or res_file.stem)
            res_level = int(body.get("level", level))
            existing_res = db.get(ResultRow, exp_id)
            if existing_res is None:
                db.add(ResultRow(exp_id=exp_id, level=res_level, body=body))
            else:
                existing_res.level = res_level
                existing_res.body = body

    if activate:
        for row in db.execute(select(DatasetRow)).scalars().all():
            row.active = False

    ds_row = db.get(DatasetRow, level)
    if ds_row is None:
        ds_row = DatasetRow(level=level, active=activate)
        db.add(ds_row)
    elif activate:
        ds_row.active = True

    ds_row.seed = int(ds.meta.seed)
    ds_row.loaded_at = datetime.now(UTC).replace(tzinfo=None)
    ds_row.n_accounts = int(ds.meta.n_accounts)
    ds_row.n_payments = len(pay_df)
    ds_row.n_rings = int(ds.meta.n_rings)
    ds_row.start_ts = ds.meta.start_ts
    ds_row.end_ts = ds.meta.end_ts

    db.commit()
    db.refresh(ds_row)
    return ds_row


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="api.app.loader", description="Load a simulated dataset into PostgreSQL"
    )
    parser.add_argument("--level", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--toy", action="store_true")
    parser.add_argument("--data", type=Path, default=None)
    parser.add_argument("--results", type=Path, default=None)
    parser.add_argument("--no-activate", action="store_true")
    args = parser.parse_args(argv)

    data_root = Path(os.environ.get("DATA_DIR", "data"))
    results_dir = args.results or Path(os.environ.get("RESULTS_DIR", "results"))
    folder_name = f"toy_seed{args.seed}" if args.toy else f"level{args.level}_seed{args.seed}"
    data_dir = args.data or (data_root / "sim" / folder_name)

    engine = make_engine(get_database_url())
    try:
        with Session(engine) as db:
            ds_row = load_dataset_into_db(
                db,
                data_dir=data_dir,
                results_dir=results_dir,
                activate=not args.no_activate,
            )
            print(
                f"Loaded level {ds_row.level} (seed={ds_row.seed}): "
                f"{ds_row.n_accounts} accounts, {ds_row.n_payments} payments, "
                f"{ds_row.n_rings} rings"
            )
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
