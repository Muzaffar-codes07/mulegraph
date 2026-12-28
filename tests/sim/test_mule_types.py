"""Tests for student, sold/rented, and dormant mules and recruitment-relative ages (#36)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from mulegraph.days import DAY_1, day_of
from mulegraph.eval.labels import MULE_ROLES
from mulegraph.sim import SimConfig, World
from mulegraph.sim.gangs import (
    MULE_HANDOVER_KEEP_PAISE,
    MULE_SOURCES,
    SOURCE_AGE_DAYS,
    GangPlanner,
)
from mulegraph.sim.ledger import TaintLedger
from mulegraph.sim.personas import build_population


def _replay_mule_sources(cfg: SimConfig) -> dict[str, str]:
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


def test_dormant_mules_quiet_before_recruited() -> None:
    cfg = SimConfig.for_level(3, seed=42, n_accounts=2_000, n_banks=8, days=45)
    out = World(cfg).run()
    sources = _replay_mule_sources(cfg)
    assert set(sources.values()) == set(MULE_SOURCES)

    tr = out.truth.accounts
    mules = tr[tr["role"].isin(MULE_ROLES)].merge(
        out.accounts[["account_id", "persona", "opened_at"]],
        on="account_id",
        validate="one_to_one",
    )
    dormant = mules[mules["account_id"].map(sources) == "dormant"]
    assert not dormant.empty
    assert (dormant["persona"] == "salaried").any() or (dormant["persona"] == "elderly").any()

    pay = out.payments
    for row in dormant.itertuples(index=False):
        before = pay[
            (pay["ts"] < row.recruited_at)
            & ((pay["src_account"] == row.account_id) | (pay["dst_account"] == row.account_id))
        ]
        assert before.empty, f"Dormant mule {row.account_id} had payments before recruitment"

        salary_or_pension = pay[
            (pay["dst_account"] == row.account_id) & pay["channel"].isin(["SALARY", "PENSION"])
        ]
        assert salary_or_pension.empty, f"Dormant mule {row.account_id} received salary/pension"


def test_account_age_counted_from_recruitment() -> None:
    cfg = SimConfig.for_level(3, seed=42, n_accounts=2_000, n_banks=8, days=45)
    out = World(cfg).run()
    sources = _replay_mule_sources(cfg)

    mules = out.truth.accounts[out.truth.accounts["role"].isin(MULE_ROLES)].merge(
        out.accounts[["account_id", "opened_at"]], on="account_id", validate="one_to_one"
    )
    mules["source"] = mules["account_id"].map(sources)
    mules["age_at_recruit_days"] = (mules["recruited_at"] - mules["opened_at"]) / pd.Timedelta(
        days=1
    )

    for src, (lo, hi) in SOURCE_AGE_DAYS.items():
        grp = mules[mules["source"] == src]
        assert not grp.empty
        assert (grp["age_at_recruit_days"] >= lo).all()
        assert (grp["age_at_recruit_days"] <= hi).all()

    # Later-recruited student mules can open mid-simulation (opened_at > DAY_1), proving
    # account age is measured back from recruited_at rather than Day 1.
    late_students = mules[
        (mules["source"] == "student") & (mules["recruited_at"] > DAY_1 + pd.Timedelta(days=20))
    ]
    if not late_students.empty:
        assert (late_students["opened_at"] > DAY_1).any()


def test_students_keep_habits_and_sold_activity_fades() -> None:
    cfg = SimConfig.for_level(3, seed=42, n_accounts=2_000, n_banks=8, days=45)
    out = World(cfg).run()
    sources = _replay_mule_sources(cfg)
    end_ts = DAY_1 + pd.Timedelta(days=cfg.days)

    pay = out.payments.merge(out.truth.payments, on="txn_id", validate="one_to_one")
    normal_pay = pay[pay["scam_case_id"].isna()]
    mules = (
        out.truth.accounts[out.truth.accounts["role"].isin(MULE_ROLES)]
        .merge(out.accounts[["account_id", "opened_at"]], on="account_id", validate="one_to_one")
        .copy()
    )
    mules["source"] = mules["account_id"].map(sources)
    mules["recruit_day"] = mules["recruited_at"].map(lambda ts: day_of(ts, n_days=45))

    # Students keep roughly the same daily normal activity after recruitment as before.
    students = mules[(mules["source"] == "student") & (mules["recruit_day"].between(5, 35))]
    assert not students.empty
    pre_txns = 0
    post_txns = 0
    pre_days = 0.0
    post_days = 0.0
    for row in students.itertuples(index=False):
        touch = normal_pay[
            (normal_pay["src_account"] == row.account_id)
            | (normal_pay["dst_account"] == row.account_id)
        ]
        win_start = max(DAY_1, row.opened_at)
        pre_days += max(0.0, (row.recruited_at - win_start) / pd.Timedelta(days=1))
        post_days += max(0.0, (end_ts - row.recruited_at) / pd.Timedelta(days=1))
        pre_txns += int((touch["ts"] < row.recruited_at).sum())
        post_txns += int((touch["ts"] >= row.recruited_at).sum())
    assert pre_days > 0 and post_days > 0
    pre_rate = pre_txns / pre_days
    post_rate = post_txns / post_days
    assert post_rate >= pre_rate * 0.5, f"student rate faded from {pre_rate:.2f} to {post_rate:.2f}"

    # Sold accounts fade to zero normal activity after 5 days and stop getting salary/pension.
    sold = mules[mules["source"] == "sold"]
    assert not sold.empty
    for row in sold.itertuples(index=False):
        post_pay = pay[
            (pay["dst_account"] == row.account_id)
            & (pay["ts"] >= row.recruited_at)
            & pay["channel"].isin(["SALARY", "PENSION"])
        ]
        assert post_pay.empty, f"Sold mule {row.account_id} received salary/pension after recruit"

    mid_sold = sold[sold["recruit_day"].between(10, 35)]
    assert not mid_sold.empty
    sold_pre = 0
    sold_faded = 0
    sold_pre_days = 0.0
    sold_faded_days = 0.0
    for row in mid_sold.itertuples(index=False):
        touch = normal_pay[
            (normal_pay["src_account"] == row.account_id)
            | (normal_pay["dst_account"] == row.account_id)
        ]
        sold_pre += int((touch["ts"] < row.recruited_at).sum())
        faded_start = row.recruited_at + pd.Timedelta(days=5)
        sold_faded += int((touch["ts"] >= faded_start).sum())
        sold_pre_days += max(
            0.0, (row.recruited_at - max(DAY_1, row.opened_at)) / pd.Timedelta(days=1)
        )
        sold_faded_days += max(0.0, (end_ts - faded_start) / pd.Timedelta(days=1))
    assert sold_pre > 0 and sold_pre_days > 0 and sold_faded_days > 0
    sold_pre_rate = sold_pre / sold_pre_days
    sold_faded_rate = sold_faded / sold_faded_days
    assert sold_faded_rate < sold_pre_rate * 0.65, (
        f"sold rate did not fade: pre={sold_pre_rate:.2f}/d, post5d={sold_faded_rate:.2f}/d"
    )


def test_mules_have_small_clean_balance_and_natural_pre_withdrawals() -> None:
    max_clean_paise = {
        "dormant": MULE_HANDOVER_KEEP_PAISE["dormant"],
        "sold": 300_000,
        "student": 2_000_000,
    }
    for cfg in (
        SimConfig.for_level(3, seed=42, toy=True),
        SimConfig.for_level(3, seed=42, n_accounts=2_000, n_banks=8, days=45),
    ):
        out = World(cfg).run()
        sources = _replay_mule_sources(cfg)
        tr = out.truth.accounts
        pay = out.payments

        # Every payment timestamp across the whole dataset uses whole seconds.
        assert (pay["ts"].dt.microsecond == 0).all()

        innocent_ids = set(tr.loc[tr["role"] == "normal", "account_id"])
        innocent_atm = pay[
            (pay["src_account"].isin(innocent_ids)) & (pay["channel"] == "ATM_CASHOUT")
        ]
        max_innocent_atm = int(innocent_atm["amount_paise"].max())

        mules = tr[tr["role"].isin(MULE_ROLES)].merge(
            out.accounts[["account_id", "initial_balance_paise"]],
            on="account_id",
            validate="one_to_one",
        )
        bals: list[int] = []
        for row in mules.itertuples(index=False):
            before = pay[pay["ts"] < row.recruited_at]
            mule_atm = before[
                (before["src_account"] == row.account_id) & (before["channel"] == "ATM_CASHOUT")
            ]
            if not mule_atm.empty:
                assert int(mule_atm["amount_paise"].max()) <= max_innocent_atm

            inflow = int(before.loc[before["dst_account"] == row.account_id, "amount_paise"].sum())
            outflow = int(before.loc[before["src_account"] == row.account_id, "amount_paise"].sum())
            bal = int(row.initial_balance_paise) + inflow - outflow
            bals.append(bal)
            cap = max_clean_paise[sources[row.account_id]]
            assert 0 <= bal <= cap, f"{row.account_id} ({sources[row.account_id]}) had {bal} paise"
        assert float(np.median(bals)) <= 150_000
        assert float(np.percentile(bals, 90)) <= 500_000
