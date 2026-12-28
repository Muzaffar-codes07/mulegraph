"""Tests for harder data: high-volume look-alikes, Level 3 camouflage, and giveaways (#153)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from mulegraph.days import DAY_1, day_of
from mulegraph.eval.labels import MULE_ROLES
from mulegraph.sim import SimConfig, World


def _max_7d_outflow(pay: pd.DataFrame, account_ids: set[str]) -> dict[str, int]:
    sub = pay[pay["src_account"].isin(account_ids)].sort_values("ts")
    best: dict[str, int] = {a: 0 for a in account_ids}
    week_ns = 7 * 24 * 3600 * 1_000_000_000
    for acc, grp in sub.groupby("src_account"):
        ts = grp["ts"].astype("int64").to_numpy()
        amts = grp["amount_paise"].to_numpy()
        left = 0
        cur = 0
        hi = 0
        for right in range(len(ts)):
            cur += int(amts[right])
            while ts[right] - ts[left] > week_ns:
                cur -= int(amts[left])
                left += 1
            if cur > hi:
                hi = cur
        best[str(acc)] = hi
    return best


def test_lookalikes_match_mule_weekly_amounts() -> None:
    cfg = SimConfig.for_level(3, seed=42, n_accounts=2_000, n_banks=8, days=45)
    out = World(cfg).run()
    tr = out.truth.accounts
    mules = set(tr.loc[tr["role"].isin(MULE_ROLES), "account_id"])
    looks = set(tr.loc[tr["role"] == "lookalike", "account_id"])

    mule_peak = list(_max_7d_outflow(out.payments, mules).values())
    typical_mule_7d = float(np.median(mule_peak))
    assert typical_mule_7d >= 5_000_000  # ₹50,000+

    look_peak = list(_max_7d_outflow(out.payments, looks).values())
    match_share = float(np.mean([v >= typical_mule_7d for v in look_peak]))
    big_share = float(np.mean([v >= 5_000_000 for v in look_peak]))
    assert big_share >= 0.30, f"expected >=30% lookalikes sending >=₹50k/wk, got {big_share:.1%}"
    assert match_share >= 0.15, (
        f"expected >=15% lookalikes matching median mule ({typical_mule_7d / 100:.0f}), "
        f"got {match_share:.1%}"
    )


def test_level3_mule_camouflage_keeps_half_normal_activity() -> None:
    cfg = SimConfig.for_level(3, seed=42, n_accounts=2_000, n_banks=8, days=45)
    out = World(cfg).run()
    end_ts = DAY_1 + pd.Timedelta(days=cfg.days)

    pay = out.payments.merge(out.truth.payments, on="txn_id", validate="one_to_one")
    normal_pay = pay[pay["scam_case_id"].isna()]
    acc = out.accounts.merge(out.truth.accounts, on="account_id", validate="one_to_one")

    # Measure normal daily activity rate per persona for innocent peers.
    normal_acc = acc[acc["role"] == "normal"]
    counts = pd.concat(
        [
            normal_pay.loc[normal_pay["src_account"].isin(normal_acc["account_id"]), "src_account"],
            normal_pay.loc[normal_pay["dst_account"].isin(normal_acc["account_id"]), "dst_account"],
        ]
    ).value_counts()

    peer_rate: dict[str, float] = {}
    for persona in ("student", "salaried", "elderly"):
        sub = normal_acc[normal_acc["persona"] == persona]
        active_days = (end_ts - sub["opened_at"].clip(lower=DAY_1)) / pd.Timedelta(days=1)
        tot_days = float(active_days.sum())
        tot_txns = int(counts.reindex(sub["account_id"]).fillna(0).sum())
        peer_rate[persona] = tot_txns / tot_days

    mules = acc[acc["role"].isin(MULE_ROLES)].copy()
    mules["recruit_day"] = mules["recruited_at"].map(lambda ts: day_of(ts, n_days=45))
    post_mules = mules[mules["recruit_day"] <= 35]
    assert not post_mules.empty

    ratios: list[float] = []
    for row in post_mules.itertuples(index=False):
        touch = normal_pay[
            (normal_pay["src_account"] == row.account_id)
            | (normal_pay["dst_account"] == row.account_id)
        ]
        post_txns = int((touch["ts"] >= row.recruited_at).sum())
        post_days = float((end_ts - row.recruited_at) / pd.Timedelta(days=1))
        base = peer_rate[str(row.persona)]
        ratios.append((post_txns / post_days) / base)

    avg_camouflage = float(np.mean(ratios))
    assert 0.30 <= avg_camouflage <= 0.70, f"expected ~50% camouflage, got {avg_camouflage:.2f}"


def test_innocent_silent_accounts_low_balances_and_large_atms() -> None:
    cfg = SimConfig.for_level(3, seed=42, n_accounts=2_000, n_banks=8, days=45)
    out = World(cfg).run()
    acc = out.accounts.merge(out.truth.accounts, on="account_id", validate="one_to_one")
    normal = acc[(acc["role"] == "normal") & (acc["persona"] != "cash_sink")]
    mules = acc[acc["role"].isin(MULE_ROLES)]
    pay = out.payments

    # 1. Silent innocent accounts: open before Day 1, quiet >=20 days, then active later.
    pre_normal = normal[normal["opened_at"] < DAY_1]
    pre_ids = set(pre_normal["account_id"])
    touched = pd.concat(
        [
            pay.loc[pay["src_account"].isin(pre_ids), ["src_account", "ts"]].rename(
                columns={"src_account": "account_id"}
            ),
            pay.loc[pay["dst_account"].isin(pre_ids), ["dst_account", "ts"]].rename(
                columns={"dst_account": "account_id"}
            ),
        ]
    )
    first_ts = touched.groupby("account_id")["ts"].min()
    silent_normal = first_ts[first_ts >= DAY_1 + pd.Timedelta(days=20)]
    assert len(silent_normal) >= 5

    # 2. Starting balances overlap: innocent accounts <= ₹1,000 and some mules > ₹1,000.
    low_innocent_share = float((normal["initial_balance_paise"] <= 100_000).mean())
    assert low_innocent_share >= 0.05
    assert (mules["initial_balance_paise"] > 100_000).any()

    # 3. Occasional >₹8,000 ATM cash withdrawals by innocent accounts.
    innocent_ids = set(acc.loc[acc["role"] == "normal", "account_id"])
    big_innocent_atm = pay[
        (pay["src_account"].isin(innocent_ids))
        & (pay["channel"] == "ATM_CASHOUT")
        & (pay["amount_paise"] > 800_000)
    ]
    assert len(big_innocent_atm) >= 5
