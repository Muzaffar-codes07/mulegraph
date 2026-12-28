"""Full-size level 3 scale and mule-prevalence tests (#114 / FR-SIM-01, FR-SIM-06)."""

from __future__ import annotations

import time

import pytest

from mulegraph.days import day_of
from mulegraph.eval.labels import MULE_ROLES
from mulegraph.sim import SimConfig, World
from mulegraph.sim.world import SimOutput

N_DAYS = 45
N_ACCOUNTS = 20_000


@pytest.fixture(scope="module")
def level3_full_run() -> tuple[SimOutput, float]:
    cfg = SimConfig.for_level(3, seed=42)
    t0 = time.perf_counter()
    out = World(cfg).run()
    elapsed_s = time.perf_counter() - t0
    return out, elapsed_s


@pytest.mark.slow
def test_sim_scale(level3_full_run: tuple[SimOutput, float]) -> None:
    out, elapsed_s = level3_full_run
    assert elapsed_s < 15 * 60

    cash_sinks = out.accounts[out.accounts["persona"] == "cash_sink"]
    assert len(out.accounts) == N_ACCOUNTS
    assert len(cash_sinks) == 8
    assert 6 <= out.accounts["bank_id"].nunique() <= 8
    assert 1_000_000 <= len(out.payments) <= 2_000_000

    roles = out.truth.accounts["role"]
    n_mules = int(roles.isin(MULE_ROLES).sum())
    n_lookalikes = int((roles == "lookalike").sum())
    assert n_lookalikes >= n_mules
    assert not out.complaints.empty


@pytest.mark.slow
def test_mule_prevalence(level3_full_run: tuple[SimOutput, float]) -> None:
    out, _ = level3_full_run
    mules = out.truth.accounts[out.truth.accounts["role"].isin(MULE_ROLES)]

    mule_share = len(mules) / len(out.accounts)
    assert 0.015 <= mule_share <= 0.020

    n_rings = int(mules["ring_id"].nunique())
    assert 60 <= n_rings <= 80
    assert out.meta.n_rings == n_rings

    ring_start_days = (
        mules.groupby("ring_id")["recruited_at"].min().map(lambda ts: day_of(ts, n_days=N_DAYS))
    )
    assert int((ring_start_days >= 31).sum()) >= 15
