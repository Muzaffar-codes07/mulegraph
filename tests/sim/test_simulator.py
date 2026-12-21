"""Tests for the MuleGraph payment simulator (FR-SIM-01..FR-SIM-12)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd
import pytest

from mulegraph import io, truth
from mulegraph.sim import SimConfig, World


def _hash_dir(folder: Path) -> dict[str, str]:
    """Return SHA-256 hashes of all Parquet files in a dataset directory."""
    digests: dict[str, str] = {}
    for p in sorted(folder.glob("*.parquet")):
        digests[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
    return digests


def _check_taint_conservation(truth_obj: truth.Truth, payments: pd.DataFrame) -> None:
    """Every scam rupee must be conserved to the exact paisa."""
    ledger = truth_obj.ledger
    assert not ledger.empty, "expected non-empty ledger"

    # For each (scam_case_id, account_id), sum(in) - sum(out) == final held_after_paise
    ordered = ledger.sort_values(["scam_case_id", "account_id", "ts", "txn_id"], kind="mergesort")
    grouped = ordered.groupby(["scam_case_id", "account_id"], sort=False)
    for (case_id, acc_id), grp in grouped:
        net = int(grp["amount_in_paise"].sum()) - int(grp["amount_out_paise"].sum())
        final_held = int(grp["held_after_paise"].iloc[-1])
        assert net == final_held, f"{case_id}/{acc_id}: net {net} != final_held {final_held}"

    # Per scam case: total injected from victim == sum of final held across all accounts
    pay_by_txn = payments.set_index("txn_id")
    for case_id, c_grp in ordered.groupby("scam_case_id", sort=False):
        final_per_acc = c_grp.groupby("account_id")["held_after_paise"].last()
        total_held = int(final_per_acc.sum())

        # Victim payment is the first row in payments_truth for this case with src not in ledger
        case_txns = truth_obj.payments[truth_obj.payments["scam_case_id"] == case_id]["txn_id"]
        sub_pay = pay_by_txn.loc[case_txns]
        # Total injected = sum of ledger amount_in for transactions whose src had no prior debit row
        debit_txns = set(c_grp.loc[c_grp["amount_out_paise"] > 0, "txn_id"].tolist())
        inject_rows = c_grp[(c_grp["amount_in_paise"] > 0) & (~c_grp["txn_id"].isin(debit_txns))]
        total_stolen = int(inject_rows["amount_in_paise"].sum())
        assert total_stolen > 0, f"{case_id}: no stolen amount injected"
        assert total_stolen == total_held, (
            f"{case_id}: stolen {total_stolen} != total_held {total_held}"
        )
        assert not sub_pay.empty


def _check_balances_never_negative(accounts: pd.DataFrame, payments: pd.DataFrame) -> None:
    """Replay all payments in chronological order and verify balances stay >= 0."""
    balances = dict(
        zip(
            accounts["account_id"].tolist(),
            accounts["initial_balance_paise"].astype(int).tolist(),
            strict=True,
        )
    )
    ordered = payments.sort_values(["ts", "txn_id"], kind="mergesort")
    for row in ordered.itertuples(index=False):
        src = row.src_account
        dst = row.dst_account
        amt = int(row.amount_paise)
        assert amt > 0
        balances[src] -= amt
        assert balances[src] >= 0, (
            f"Negative balance for {src} at txn {row.txn_id}: {balances[src]}"
        )
        balances[dst] += amt


def test_toy_dataset_schema(tmp_path: Path) -> None:
    cfg = SimConfig.for_toy(seed=42)
    out = World(cfg).run()
    out.write(tmp_path)

    ds = io.read_dataset(tmp_path)
    assert ds.meta.n_accounts == 200
    assert ds.meta.n_rings == 1
    assert len(ds.accounts) == 200
    assert len(ds.payments) > 0
    assert set(vars(ds)) == {"accounts", "payments", "complaints", "meta"}

    # All references valid
    valid_acc = set(ds.accounts["account_id"])
    assert set(ds.payments["src_account"]).issubset(valid_acc)
    assert set(ds.payments["dst_account"]).issubset(valid_acc)
    valid_txn = set(ds.payments["txn_id"])
    assert set(ds.complaints["txn_id"]).issubset(valid_txn)
    assert set(ds.complaints["victim_account"]).issubset(valid_acc)

    # Truth tables valid and isolated
    tr = truth.load_truth(tmp_path)
    assert len(tr.accounts) == 200
    assert len(tr.payments) == len(ds.payments)
    assert set(tr.accounts["account_id"]) == valid_acc


def test_taint_conservation(tmp_path: Path) -> None:
    out = World(SimConfig.for_toy(seed=42)).run()
    out.write(tmp_path)
    ds = io.read_dataset(tmp_path)
    tr = truth.load_truth(tmp_path)
    _check_taint_conservation(tr, ds.payments)


def test_balances_never_negative() -> None:
    out = World(SimConfig.for_toy(seed=42)).run()
    _check_balances_never_negative(out.accounts, out.payments)


def test_determinism(tmp_path: Path) -> None:
    dir_a = tmp_path / "run_a"
    dir_b = tmp_path / "run_b"
    World(SimConfig.for_toy(seed=42)).run().write(dir_a)
    World(SimConfig.for_toy(seed=42)).run().write(dir_b)
    assert _hash_dir(dir_a) == _hash_dir(dir_b)


def test_persona_mix() -> None:
    cfg = SimConfig.for_level(3, seed=42, n_accounts=2_000, n_banks=8, n_rings=7, days=10)
    out = World(cfg).run()
    reg = out.accounts[out.accounts["persona"] != "cash_sink"]
    shares = reg["persona"].value_counts(normalize=True)
    assert abs(shares["student"] - 0.25) < 0.02
    assert abs(shares["salaried"] - 0.35) < 0.02
    assert abs(shares["shopkeeper"] - 0.15) < 0.02
    assert abs(shares["elderly"] - 0.15) < 0.02
    assert abs(shares["merchant"] - 0.10) < 0.02


def test_lookalike_count() -> None:
    cfg = SimConfig.for_level(3, seed=42, n_accounts=2_000, n_banks=8, n_rings=7, days=10)
    out = World(cfg).run()
    roles = out.acc_truth["role"].value_counts()
    n_mules = int(roles.get("mule_l1", 0) + roles.get("mule_l2", 0) + roles.get("cashout", 0))
    n_lookalikes = int(roles.get("lookalike", 0))
    assert n_lookalikes >= n_mules > 0


def test_layering_paths(tmp_path: Path) -> None:
    out = World(SimConfig.for_toy(seed=42)).run()
    out.write(tmp_path)
    ds = io.read_dataset(tmp_path)
    tr = truth.load_truth(tmp_path)

    pay = ds.payments.merge(tr.payments, on="txn_id")
    scam = pay[pay["scam_case_id"].notna()]
    assert not scam.empty
    roles = dict(zip(tr.accounts["account_id"], tr.accounts["role"], strict=True))
    src_roles = scam["src_account"].map(roles)
    dst_roles = scam["dst_account"].map(roles)
    # Victim -> L1, L1 -> L2, and L2 -> cashout should all occur
    assert ((src_roles == "victim") & (dst_roles == "mule_l1")).any()
    assert ((src_roles == "mule_l1") & (dst_roles == "mule_l2")).any()
    assert (dst_roles == "cashout").any()


def test_complaints_after_payment() -> None:
    cfg = SimConfig.for_level(3, seed=42, n_accounts=2_000, n_banks=8, n_rings=10, days=15)
    out = World(cfg).run()
    assert not out.complaints.empty
    merged = out.complaints.merge(
        out.payments[["txn_id", "ts", "amount_paise"]], on="txn_id", suffixes=("", "_pay")
    )
    delay_h = (merged["reported_at"] - merged["ts"]).dt.total_seconds() / 3600.0
    assert (delay_h >= 0.99).all(), f"min delay {delay_h.min()} < 1h"
    assert (delay_h <= 72.01).all(), f"max delay {delay_h.max()} > 72h"
    assert (merged["amount_paise"] == merged["amount_paise_pay"]).all()


def test_dial_monotonic() -> None:
    cfgs = [
        SimConfig.for_level(lvl, seed=42, n_accounts=600, n_banks=6, n_rings=3, days=12)
        for lvl in range(1, 6)
    ]
    for a, b in zip(cfgs, cfgs[1:], strict=False):
        assert b.camouflage >= a.camouflage
        assert b.delay_median_min > a.delay_median_min
        assert b.hops_max >= a.hops_max
        assert b.split_max_paise <= a.split_max_paise
        assert b.mule_age_max_days >= a.mule_age_max_days

    # Check actual generated outputs follow monotonic age trend (level 1 < level 5)
    o1 = World(cfgs[0]).run()
    o5 = World(cfgs[4]).run()
    m1 = o1.acc_truth[o1.acc_truth["role"].isin(["mule_l1", "mule_l2", "cashout"])]["account_id"]
    m5 = o5.acc_truth[o5.acc_truth["role"].isin(["mule_l1", "mule_l2", "cashout"])]["account_id"]
    age1 = (
        pd.Timestamp(cfgs[0].start) - o1.accounts[o1.accounts["account_id"].isin(m1)]["opened_at"]
    ).dt.days.median()
    age5 = (
        pd.Timestamp(cfgs[4].start) - o5.accounts[o5.accounts["account_id"].isin(m5)]["opened_at"]
    ).dt.days.median()
    assert age5 > age1


@pytest.mark.slow
def test_mule_prevalence() -> None:
    cfg = SimConfig.for_level(3, seed=42)
    out = World(cfg).run()
    roles = out.acc_truth["role"].value_counts()
    n_mules = int(roles.get("mule_l1", 0) + roles.get("mule_l2", 0) + roles.get("cashout", 0))
    share = n_mules / len(out.accounts)
    assert 0.015 <= share <= 0.022, f"mule share {share:.4f} outside 1.5-2.0%"
    assert 60 <= out.meta.n_rings <= 80
    # At least 15 rings active in the test window (final 1/3 of days)
    test_start = pd.Timestamp(cfg.start) + pd.Timedelta(days=int(cfg.days * 2 / 3))
    late_rings = out.acc_truth[out.acc_truth["recruited_at"] >= test_start]["ring_id"].nunique()
    assert late_rings >= 15, f"only {late_rings} rings in test window"


def test_rings_cross_banks() -> None:
    """FR-SIM-05: scam rings must span multiple banks."""
    cfg = SimConfig.for_level(3, seed=42, n_accounts=2_000, n_banks=8, n_rings=10, days=15)
    out = World(cfg).run()
    merged = out.acc_truth.merge(out.accounts[["account_id", "bank_id"]], on="account_id")
    rings = merged[merged["ring_id"].notna()]
    assert not rings.empty
    banks_per_ring = rings.groupby("ring_id")["bank_id"].nunique()
    assert (banks_per_ring >= 2).all(), f"single-bank ring found: {banks_per_ring.to_dict()}"


@pytest.mark.slow
def test_sim_scale() -> None:
    """FR-SIM-01: ~20,000 accounts across 6-8 banks over 45 days, ~1-2M payments."""
    cfg = SimConfig.for_level(3, seed=42)
    out = World(cfg).run()
    assert len(out.accounts) == 20_000
    assert 6 <= out.accounts[out.accounts["persona"] != "cash_sink"]["bank_id"].nunique() <= 8
    assert 900_000 <= len(out.payments) <= 2_500_000
