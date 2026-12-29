"""Tests for difficulty levels 1 to 5 and monotonic dial progression on generated data (#119)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from mulegraph.days import DAY_1, day_of
from mulegraph.eval.labels import MULE_ROLES
from mulegraph.sim import SimConfig, World


def _measure_level(level: int) -> dict[str, float]:
    cfg = SimConfig.for_level(level, seed=42, n_accounts=1_500, n_banks=8, days=45)
    out = World(cfg).run()
    end_ts = DAY_1 + pd.Timedelta(days=cfg.days)

    acc = out.accounts.merge(out.truth.accounts, on="account_id", validate="one_to_one")
    pay = out.payments.merge(out.truth.payments, on="txn_id", validate="one_to_one")
    roles = acc.set_index("account_id")["role"].to_dict()

    # 1. Camouflage: post-recruitment normal activity ratio vs normal peers of same persona.
    normal_pay = pay[pay["scam_case_id"].isna()]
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
        peer_rate[persona] = int(counts.reindex(sub["account_id"]).fillna(0).sum()) / float(
            active_days.sum()
        )

    mules = acc[acc["role"].isin(MULE_ROLES)].copy()
    mules["recruit_day"] = mules["recruited_at"].map(lambda ts: day_of(ts, n_days=45))
    cam_ratios: list[float] = []
    for row in mules[mules["recruit_day"] <= 35].itertuples(index=False):
        touch = normal_pay[
            (normal_pay["src_account"] == row.account_id)
            | (normal_pay["dst_account"] == row.account_id)
        ]
        post_days = float((end_ts - row.recruited_at) / pd.Timedelta(days=1))
        if post_days > 0:
            cam_ratios.append(
                (int((touch["ts"] >= row.recruited_at).sum()) / post_days)
                / peer_rate[str(row.persona)]
            )

    # 2. Forwarding delay (L1 first forward minus first theft per case, in minutes).
    scam_pay = pay[pay["scam_case_id"].notna()].copy()
    scam_pay["src_role"] = scam_pay["src_account"].map(roles)
    thefts = scam_pay[scam_pay["src_role"] == "victim"]
    l1_fwd = scam_pay[scam_pay["src_role"] == "mule_l1"]
    first_theft = thefts.groupby("scam_case_id")["ts"].min()
    first_fwd = l1_fwd.groupby("scam_case_id")["ts"].min()
    joined = pd.concat([first_theft.rename("t0"), first_fwd.rename("t1")], axis=1).dropna()
    delays_min = ((joined["t1"] - joined["t0"]) / pd.Timedelta(minutes=1)).to_numpy()

    # 3. Hops from L1 to cash-out (edges per forwarded branch to cashout or P2M shop).
    l1_to_terminal_hops: list[int] = []
    for _, grp in scam_pay.groupby("scam_case_id"):
        fwd = grp[grp["src_role"] != "victim"].sort_values(["ts", "txn_id"])
        depth: dict[str, int] = {}
        for row in fwd.itertuples(index=False):
            d_src = 0 if row.src_role == "mule_l1" else depth.get(row.src_account, 1)
            d_dst = d_src + 1
            if row.dst_account not in depth:
                depth[row.dst_account] = d_dst
            if row.channel == "P2M" or roles.get(row.dst_account) == "cashout":
                l1_to_terminal_hops.append(d_dst)

    # 4. Forwarding split sizes (paise, excluding victim thefts).
    forwards = scam_pay[scam_pay["src_role"] != "victim"]

    # 5. Mule account age at recruitment (days).
    ages_days = ((mules["recruited_at"] - mules["opened_at"]) / pd.Timedelta(days=1)).to_numpy()

    return {
        "camouflage": float(np.mean(cam_ratios)),
        "delay_min": float(np.median(delays_min)),
        "hops": float(np.mean(l1_to_terminal_hops)),
        "split_paise": float(forwards["amount_paise"].median()),
        "mule_age_days": float(np.median(ages_days)),
    }


def test_all_five_level_configs_load() -> None:
    cfgs = [SimConfig.for_level(level, seed=42) for level in range(1, 6)]
    assert [c.level for c in cfgs] == [1, 2, 3, 4, 5]
    assert [c.camouflage for c in cfgs] == [0.0, 0.25, 0.50, 0.75, 1.00]
    assert [c.delay_median_min for c in cfgs] == [10.0, 60.0, 240.0, 720.0, 2160.0]
    assert [c.split_cap_paise for c in cfgs] == [
        5_000_000,
        2_000_000,
        1_500_000,
        1_000_000,
        500_000,
    ]


def test_dial_monotonic() -> None:
    metrics = [_measure_level(level) for level in range(1, 6)]

    cam = [m["camouflage"] for m in metrics]
    delay = [m["delay_min"] for m in metrics]
    hops = [m["hops"] for m in metrics]
    split = [m["split_paise"] for m in metrics]
    age = [m["mule_age_days"] for m in metrics]

    for i in range(4):
        assert cam[i] < cam[i + 1], f"camouflage not rising at level {i + 1}->{i + 2}: {cam}"
        assert delay[i] < delay[i + 1], f"delay not rising at level {i + 1}->{i + 2}: {delay}"
        assert hops[i] < hops[i + 1], f"hops not rising at level {i + 1}->{i + 2}: {hops}"
        assert split[i] > split[i + 1], f"split not falling at level {i + 1}->{i + 2}: {split}"
        assert age[i] < age[i + 1], f"mule age not rising at level {i + 1}->{i + 2}: {age}"
