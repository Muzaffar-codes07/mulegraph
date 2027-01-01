"""Tests for difficulty levels 1 to 5 and monotonic dial progression on generated data (#119)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from mulegraph.days import DAY_1, day_of
from mulegraph.eval.labels import MULE_ROLES
from mulegraph.sim import SimConfig, World


def _measure_level(level: int, seed: int = 42, n_accounts: int = 4_000) -> dict[str, float]:
    cfg = SimConfig.for_level(level, seed=seed, n_accounts=n_accounts, n_banks=8, days=45)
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

    # 2. Forwarding delay across all hops (each mule forward minus its earliest scam inflow).
    scam_pay = pay[pay["scam_case_id"].notna()].copy()
    scam_pay["src_role"] = scam_pay["src_account"].map(roles)
    first_in = (
        scam_pay.groupby(["scam_case_id", "dst_account"])["ts"]
        .min()
        .rename("arrived")
        .reset_index()
        .rename(columns={"dst_account": "src_account"})
    )
    forwards = scam_pay[scam_pay["src_role"] != "victim"].merge(
        first_in, on=["scam_case_id", "src_account"], how="inner"
    )
    all_delays_min = ((forwards["ts"] - forwards["arrived"]) / pd.Timedelta(minutes=1)).to_numpy()

    # 3. Hops from first scam receiver to cashout / P2M shop.
    hop_counts: list[int] = []
    for _, grp in scam_pay.groupby("scam_case_id"):
        ordered = grp.sort_values(["ts", "txn_id"])
        depth: dict[str, int] = {}
        for row in ordered.itertuples(index=False):
            if row.src_role == "victim":
                depth.setdefault(row.dst_account, 0)
            else:
                d_src = depth.get(row.src_account, 0)
                d_dst = d_src + 1
                depth.setdefault(row.dst_account, d_dst)
                if row.channel == "P2M" or roles.get(row.dst_account) == "cashout":
                    hop_counts.append(d_dst)

    # 4. Mule account age at recruitment (days) and active mules receiving scam money.
    ages_days = ((mules["recruited_at"] - mules["opened_at"]) / pd.Timedelta(days=1)).to_numpy()
    active_mules = int(
        scam_pay.loc[
            scam_pay["dst_account"].isin(set(mules["account_id"])), "dst_account"
        ].nunique()
    )

    return {
        "camouflage": float(np.mean(cam_ratios)),
        "delay_min": float(np.median(all_delays_min)),
        "hops": float(np.mean(hop_counts)),
        "split_paise": float(forwards["amount_paise"].median()),
        "mule_age_days": float(np.median(ages_days)),
        "mule_age_max": float(np.max(ages_days)),
        "active_mules": float(active_mules),
        "total_mules": float(len(mules)),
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
    cfgs = {level: SimConfig.for_level(level, seed=42) for level in range(1, 6)}
    metrics = {level: _measure_level(level) for level in range(1, 6)}

    cam = [metrics[i]["camouflage"] for i in range(1, 6)]
    delay = [metrics[i]["delay_min"] for i in range(1, 6)]
    hops = [metrics[i]["hops"] for i in range(1, 6)]
    split = [metrics[i]["split_paise"] for i in range(1, 6)]
    age = [metrics[i]["mule_age_days"] for i in range(1, 6)]

    for i in range(4):
        assert cam[i] < cam[i + 1], f"camouflage not rising at {i + 1}->{i + 2}: {cam}"
        assert delay[i] < delay[i + 1], f"delay not rising at {i + 1}->{i + 2}: {delay}"
        assert hops[i] < hops[i + 1], f"hops not rising at {i + 1}->{i + 2}: {hops}"
        assert split[i] > split[i + 1], f"split not falling at {i + 1}->{i + 2}: {split}"
        assert age[i] < age[i + 1], f"mule age not rising at {i + 1}->{i + 2}: {age}"

    # Verify each level is close to its YAML / #104 targets and active mules stay consistent.
    for level in range(1, 6):
        m, c = metrics[level], cfgs[level]
        assert abs(m["camouflage"] - c.camouflage) <= 0.15, (level, m["camouflage"], c.camouflage)
        assert c.hops_min - 0.1 <= m["hops"] <= c.hops_max + 0.1, (level, m["hops"])
        assert m["active_mules"] >= 0.90 * m["total_mules"], (level, m["active_mules"])

    assert metrics[1]["split_paise"] == cfgs[1].split_cap_paise
    assert metrics[5]["split_paise"] <= cfgs[5].split_cap_paise
    assert metrics[1]["mule_age_max"] <= cfgs[1].mule_age_max_days
    assert metrics[2]["mule_age_max"] <= cfgs[2].mule_age_max_days
    assert metrics[4]["mule_age_days"] >= cfgs[4].mule_age_min_days
    assert metrics[5]["mule_age_days"] >= cfgs[5].mule_age_min_days


@pytest.mark.parametrize("level", [4, 5])
def test_level4_and_5_have_no_mule_giveaways(level: int) -> None:
    out = World(SimConfig.for_level(level, seed=42, n_accounts=4_000, n_banks=8, days=45)).run()
    roles = out.truth.accounts.set_index("account_id")["role"]
    mules = set(roles.index[roles.isin(MULE_ROLES)])

    # No mule account is older than the oldest ordinary account.
    opened = out.accounts.set_index("account_id")["opened_at"]
    is_mule = opened.index.isin(mules)
    assert opened[is_mule].min() >= opened[~is_mule].min()

    # At most 7 scam payments between the same two mules in any 7 days, over all 45 days.
    pay = out.payments.merge(out.truth.payments, on="txn_id")
    pay = pay[
        pay["scam_case_id"].notna()
        & pay["src_account"].isin(mules)
        & pay["dst_account"].isin(mules)
    ]
    assert len(pay) > 0
    week = np.timedelta64(7, "D")
    for pair, ts in pay.sort_values("ts").groupby(["src_account", "dst_account"])["ts"]:
        t = ts.to_numpy()
        most = (np.searchsorted(t, t + week, side="left") - np.arange(len(t))).max()
        assert most <= 7, (pair, most)
