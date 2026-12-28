"""Tests for harder data: high-volume look-alikes, Level 3 camouflage, and giveaways (#153)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from mulegraph.days import DAY_1, day_of
from mulegraph.eval.labels import MULE_ROLES
from mulegraph.sim import SimConfig, World
from mulegraph.sim.gangs import LEVEL_SPLIT_MIN_PAISE
from mulegraph.sim.ledger import TaintLedger
from mulegraph.sim.personas import build_population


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


def _max_7d_txns(pay: pd.DataFrame, account_ids: set[str]) -> dict[str, int]:
    sub = pay[pay["src_account"].isin(account_ids)].sort_values("ts")
    best: dict[str, int] = {a: 0 for a in account_ids}
    week_ns = 7 * 24 * 3600 * 1_000_000_000
    for acc, grp in sub.groupby("src_account"):
        ts = grp["ts"].astype("int64").to_numpy()
        left = 0
        hi = 0
        for right in range(len(ts)):
            while ts[right] - ts[left] > week_ns:
                left += 1
            hi = max(hi, right - left + 1)
        best[str(acc)] = hi
    return best


def _replay_mule_sources(cfg: SimConfig) -> dict[str, str]:
    from mulegraph.sim.gangs import GangPlanner

    rng = np.random.default_rng(cfg.seed)
    start_us = int(
        pd.Timestamp(cfg.start).to_datetime64().astype("datetime64[us]").astype(np.int64)
    )
    pop = build_population(
        n_accounts=cfg.n_accounts,
        n_banks=cfg.n_banks,
        days=cfg.days,
        start_us=start_us,
        rng=rng,
    )
    ledger = TaintLedger(pop.account_ids)
    planner = GangPlanner.create(pop, ledger, cfg.days, start_us, rng, level=cfg.level)
    return {pop.account_ids[idx]: src for idx, src in planner.mule_sources.items()}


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
    sources = _replay_mule_sources(cfg)
    end_ts = DAY_1 + pd.Timedelta(days=cfg.days)

    pay = out.payments.merge(out.truth.payments, on="txn_id", validate="one_to_one")
    normal_pay = pay[pay["scam_case_id"].isna()]
    acc = out.accounts.merge(out.truth.accounts, on="account_id", validate="one_to_one")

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
    mules["source"] = mules["account_id"].map(sources)
    mules["recruit_day"] = mules["recruited_at"].map(lambda ts: day_of(ts, n_days=45))
    post_mules = mules[mules["recruit_day"] <= 35]
    assert not post_mules.empty

    all_ratios: list[float] = []
    student_ratios: list[float] = []
    sold_faded_ratios: list[float] = []
    for row in post_mules.itertuples(index=False):
        touch = normal_pay[
            (normal_pay["src_account"] == row.account_id)
            | (normal_pay["dst_account"] == row.account_id)
        ]
        post_txns = int((touch["ts"] >= row.recruited_at).sum())
        post_days = float((end_ts - row.recruited_at) / pd.Timedelta(days=1))
        base = peer_rate[str(row.persona)]
        ratio = (post_txns / post_days) / base
        all_ratios.append(ratio)
        if row.source == "student":
            student_ratios.append(ratio)
        elif row.source == "sold":
            faded_start = row.recruited_at + pd.Timedelta(days=5)
            faded_days = float((end_ts - faded_start) / pd.Timedelta(days=1))
            if faded_days > 0:
                faded_txns = int((touch["ts"] >= faded_start).sum())
                sold_faded_ratios.append((faded_txns / faded_days) / base)

    avg_camouflage = float(np.mean(all_ratios))
    avg_student = float(np.mean(student_ratios))
    avg_sold_faded = float(np.mean(sold_faded_ratios))
    assert 0.30 <= avg_camouflage <= 0.70, f"expected ~50% camouflage, got {avg_camouflage:.2f}"
    # Checking student and sold separately prevents silent fades or 100%-keep regressions.
    assert avg_student >= 0.55, f"expected student mules to stay active, got {avg_student:.2f}"
    assert 0.15 <= avg_sold_faded <= 0.65, (
        f"expected sold mules to fade to ~45% baseline, got {avg_sold_faded:.2f}"
    )


def test_innocent_silent_accounts_balances_atms_and_busy_students() -> None:
    cfg = SimConfig.for_level(3, seed=42, n_accounts=2_000, n_banks=8, days=45)
    out = World(cfg).run()
    acc = out.accounts.merge(out.truth.accounts, on="account_id", validate="one_to_one")
    normal = acc[(acc["role"] == "normal") & (acc["persona"] != "cash_sink")]
    mules = acc[acc["role"].isin(MULE_ROLES)]
    pay = out.payments

    # 1. Silent innocent accounts (including salaried/elderly): quiet >=20d, then active.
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
    silent_ids = set(first_ts[first_ts >= DAY_1 + pd.Timedelta(days=20)].index)
    assert len(silent_ids) >= 5
    silent_personas = set(pre_normal.loc[pre_normal["account_id"].isin(silent_ids), "persona"])
    assert silent_personas & {"salaried", "elderly"}, "expected some silent salaried/elderly"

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

    # 4. Some innocent students have busy spending weeks (>= ₹6,000 and >= 15 txns in 7 days).
    stu_ids = set(normal.loc[normal["persona"] == "student", "account_id"]) - silent_ids
    stu_out_peaks = _max_7d_outflow(pay, stu_ids)
    stu_txn_peaks = _max_7d_txns(pay, stu_ids)
    median_stu_out = float(np.median(list(stu_out_peaks.values())))
    busy_students = [
        acc_id
        for acc_id in stu_ids
        if stu_txn_peaks[acc_id] >= 15
        and stu_out_peaks[acc_id] >= max(600_000, median_stu_out * 2.5)
    ]
    assert len(busy_students) >= 5


def test_job_scam_keeps_level3_floor_for_large_thefts_and_one_day_world_runs() -> None:
    # 1. Job scams only dip below ₹5,000 when the stolen amount is too small to split at ₹5,000.
    from mulegraph.sim.gangs import GangPlanner, PlannedHop
    from mulegraph.sim.personas import DAY_US

    cfg = SimConfig.for_level(3, seed=42, toy=True)
    rng = np.random.default_rng(cfg.seed)
    start_us = int(
        pd.Timestamp(cfg.start).to_datetime64().astype("datetime64[us]").astype(np.int64)
    )
    pop = build_population(
        n_accounts=cfg.n_accounts,
        n_banks=cfg.n_banks,
        days=cfg.days,
        start_us=start_us,
        rng=rng,
    )
    ledger = TaintLedger(pop.account_ids)
    planner = GangPlanner.create(pop, ledger, cfg.days, start_us, rng, level=3)
    job_ring_idx = next(i for i, r in enumerate(planner.rings) if r.scam_type == "job")
    floor = LEVEL_SPLIT_MIN_PAISE[3]

    # Large job theft (>= 3 * ₹5,000) keeps all forward splits >= ₹5,000.
    big_hop = PlannedHop(
        start_us + 2 * DAY_US,
        "S9001",
        -1,
        planner.rings[job_ring_idx].mule_l1,
        2_000_000,
        "P2P",
        "theft",
        job_ring_idx,
        "full",
        "job",
    )
    planner._pending.clear()
    planner.enqueue_followup(big_hop, 2_000_000)
    big_parts = [
        h.amount_paise
        for bucket in planner._pending.values()
        for h in bucket
        if h.case_id == "S9001"
    ]
    assert big_parts and all(amt >= floor for amt in big_parts)

    # Tiny job theft (< 2 * ₹5,000) uses the ₹1,000 fallback so all L2s still receive hops.
    small_hop = PlannedHop(
        start_us + 2 * DAY_US,
        "S9002",
        -1,
        planner.rings[job_ring_idx].mule_l1,
        400_000,
        "P2P",
        "theft",
        job_ring_idx,
        "full",
        "job",
    )
    planner._pending.clear()
    planner.enqueue_followup(small_hop, 400_000)
    small_parts = [
        h.amount_paise
        for bucket in planner._pending.values()
        for h in bucket
        if h.case_id == "S9002"
    ]
    assert small_parts and any(amt < floor for amt in small_parts)

    # 2. A 1-day world runs without crashing in LookalikePlanner.
    one_day = World(SimConfig.for_level(3, seed=42, days=1, n_accounts=80, n_banks=4)).run()
    assert not one_day.payments.empty
