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

    pay = out.payments.merge(out.truth.payments, on="txn_id", validate="one_to_one")
    normal_pay = pay[pay["scam_case_id"].isna()]
    mules = out.truth.accounts[out.truth.accounts["role"].isin(MULE_ROLES)].copy()
    mules["source"] = mules["account_id"].map(sources)
    mules["recruit_day"] = mules["recruited_at"].map(lambda ts: day_of(ts, n_days=45))

    students = mules[(mules["source"] == "student") & (mules["recruit_day"] <= 35)]
    assert not students.empty
    student_post = normal_pay[
        normal_pay["src_account"].isin(students["account_id"])
        | normal_pay["dst_account"].isin(students["account_id"])
    ].merge(
        students[["account_id", "recruited_at"]],
        left_on="src_account",
        right_on="account_id",
        how="left",
    )
    student_after = student_post[
        student_post["recruited_at"].notna() & (student_post["ts"] >= student_post["recruited_at"])
    ]
    assert not student_after.empty

    mid_sold = mules[(mules["source"] == "sold") & (mules["recruit_day"].between(10, 35))]
    assert not mid_sold.empty
    pre_count = 0
    faded_count = 0
    for row in mid_sold.itertuples(index=False):
        touch = normal_pay[
            (normal_pay["src_account"] == row.account_id)
            | (normal_pay["dst_account"] == row.account_id)
        ]
        # Exclude the pre-handover ATM drain within 1h before recruited_at when counting habits.
        pre_cutoff = row.recruited_at - pd.Timedelta(hours=1)
        pre_count += int((touch["ts"] < pre_cutoff).sum())
        faded_count += int((touch["ts"] >= row.recruited_at + pd.Timedelta(days=5)).sum())
    assert pre_count > 0
    assert faded_count == 0


def test_mules_have_small_clean_balance_at_recruitment() -> None:
    for cfg in (
        SimConfig.for_level(3, seed=42, toy=True),
        SimConfig.for_level(3, seed=42, n_accounts=2_000, n_banks=8, days=45),
    ):
        out = World(cfg).run()
        sources = _replay_mule_sources(cfg)
        mules = out.truth.accounts[out.truth.accounts["role"].isin(MULE_ROLES)].merge(
            out.accounts[["account_id", "initial_balance_paise"]],
            on="account_id",
            validate="one_to_one",
        )
        pay = out.payments
        for row in mules.itertuples(index=False):
            before = pay[pay["ts"] < row.recruited_at]
            inflow = int(before.loc[before["dst_account"] == row.account_id, "amount_paise"].sum())
            outflow = int(before.loc[before["src_account"] == row.account_id, "amount_paise"].sum())
            bal = int(row.initial_balance_paise) + inflow - outflow
            cap = MULE_HANDOVER_KEEP_PAISE[sources[row.account_id]]
            assert 0 <= bal <= cap, f"{row.account_id} ({sources[row.account_id]}) had {bal} paise"
