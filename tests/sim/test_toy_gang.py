"""Tests for the toy gang dataset, taint ledger, complaints, and conservation (#108)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from mulegraph import io, truth
from mulegraph.days import DAY_1, day_of
from mulegraph.eval.labels import labels_at
from mulegraph.eval.split import left_out, split_days, split_rings
from mulegraph.sim import SimConfig, World
from mulegraph.sim.__main__ import main as sim_main

SEVEN_FILES = (
    "accounts.parquet",
    "payments.parquet",
    "complaints.parquet",
    "meta.json",
    "accounts_truth.parquet",
    "payments_truth.parquet",
    "taint_ledger.parquet",
)


def test_toy_dataset_schema(tmp_path: Path) -> None:
    assert sim_main(["run", "--level", "3", "--seed", "42", "--toy", "--out", str(tmp_path)]) == 0
    for name in SEVEN_FILES:
        assert (tmp_path / name).exists(), f"missing {name}"

    ds = io.read_dataset(tmp_path)
    tr = truth.load_truth(tmp_path)
    assert ds.meta.n_rings >= 3
    assert len(tr.accounts) == len(ds.accounts)
    assert len(tr.payments) == len(ds.payments)

    mules = tr.accounts[tr.accounts["role"].isin(["mule_l1", "mule_l2", "cashout"])]
    assert set(mules["role"]) == {"mule_l1", "mule_l2", "cashout"}
    assert (mules["recruited_at"] <= mules["first_scam_in_at"]).all()

    # #16: shops receiving P2M tainted money stop the taint and stay innocent (never mules).
    scam_txns = set(tr.payments.loc[tr.payments["scam_case_id"].notna(), "txn_id"])
    shops = set(
        ds.payments.loc[
            ds.payments["txn_id"].isin(scam_txns) & (ds.payments["channel"] == "P2M"),
            "dst_account",
        ]
    )
    assert shops and set(tr.accounts.loc[tr.accounts["account_id"].isin(shops), "role"]) <= {
        "normal",
        "lookalike",
    }

    assert not ds.complaints.empty
    merged = ds.complaints.merge(
        ds.payments[["txn_id", "ts", "src_account", "amount_paise"]],
        on="txn_id",
        validate="one_to_one",
    )
    assert (merged["victim_account"] == merged["src_account"]).all()
    assert (merged["amount_paise_x"] == merged["amount_paise_y"]).all()
    delays = merged["reported_at"] - merged["ts"]
    assert ((delays >= pd.Timedelta(hours=1)) & (delays <= pd.Timedelta(hours=72))).all()


def test_taint_conservation(tmp_path: Path) -> None:
    World(SimConfig.for_level(3, seed=42, toy=True)).run().write(tmp_path)
    ds, tr = io.read_dataset(tmp_path), truth.load_truth(tmp_path)
    pay = ds.payments.merge(tr.payments, on="txn_id", validate="one_to_one")
    scam_pay = pay[pay["scam_case_id"].notna()].sort_values(["ts", "txn_id"])
    assert not scam_pay.empty

    roles = tr.accounts.set_index("account_id")["role"].to_dict()
    by_txn = {
        int(tid): grp for tid, grp in tr.ledger.sort_values(["ts", "txn_id"]).groupby("txn_id")
    }
    held: dict[tuple[str, str], int] = {}
    stolen: dict[str, int] = {}
    cashed: dict[str, int] = {}

    for row in scam_pay.itertuples(index=False):
        cid = str(row.scam_case_id)
        if roles[row.src_account] == "victim":
            stolen[cid] = stolen.get(cid, 0) + int(row.amount_paise)
        if row.channel == "P2M" or str(row.dst_account).startswith("CASH_"):
            cashed[cid] = cashed.get(cid, 0) + int(row.amount_paise)
        for lr in by_txn[int(row.txn_id)].itertuples(index=False):
            held[(str(lr.scam_case_id), str(lr.account_id))] = int(lr.held_after_paise)
        cur_held = sum(v for (c, _), v in held.items() if c == cid)
        assert stolen.get(cid, 0) == cur_held + cashed.get(cid, 0)


def test_toy_supports_training_split() -> None:
    out = World(SimConfig.for_level(3, seed=42, toy=True)).run()
    splits = split_days(14)
    assert len(split_rings(out.truth.accounts, n_days=14)["test"]) == 1
    all_ids = pd.Index(out.accounts["account_id"])
    scam_txns = out.truth.payments[out.truth.payments["scam_case_id"].notna()]["txn_id"]
    scam_days = set(
        out.payments.loc[out.payments["txn_id"].isin(scam_txns), "ts"].map(
            lambda ts: day_of(ts, n_days=14)
        )
    )

    for part, days_range in splits.items():
        assert scam_days & set(days_range), f"expected scam payments in {part} days"
        kept = all_ids.difference(pd.Index(sorted(left_out(out.truth.accounts, part, n_days=14))))
        if part == "train":
            early_cp = DAY_1 + pd.Timedelta(days=list(days_range)[2], hours=23)
            late_cp = DAY_1 + pd.Timedelta(days=list(days_range)[-1] - 1, hours=23)
            assert labels_at(out.truth.accounts, kept, early_cp).sum() >= 1
            assert labels_at(out.truth.accounts, kept, late_cp).sum() >= 1
        else:
            cp = DAY_1 + pd.Timedelta(days=list(days_range)[-1] - 1, hours=23)
            assert labels_at(out.truth.accounts, kept, cp).sum() >= 1
