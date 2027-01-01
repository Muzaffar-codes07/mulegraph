"""Full-size scale and mule-prevalence tests across all five levels (#114, #62)."""

from __future__ import annotations

import time
from collections.abc import Callable

import pytest

from mulegraph.days import day_of
from mulegraph.eval.labels import MULE_ROLES
from mulegraph.sim import SimConfig, World
from mulegraph.sim.world import SimOutput

N_DAYS = 45
N_ACCOUNTS = 20_000


@pytest.fixture(scope="module")
def full_run_cache() -> Callable[[int], tuple[SimOutput, float]]:
    cache: dict[int, tuple[SimOutput, float]] = {}

    def _get(level: int) -> tuple[SimOutput, float]:
        if level not in cache:
            cfg = SimConfig.for_level(level, seed=42)
            t0 = time.perf_counter()
            out = World(cfg).run()
            cache[level] = (out, time.perf_counter() - t0)
        return cache[level]

    return _get


@pytest.mark.slow
def test_sim_scale(full_run_cache: Callable[[int], tuple[SimOutput, float]]) -> None:
    out, elapsed_s = full_run_cache(3)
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
@pytest.mark.parametrize("level", [1, 2, 3, 4, 5])
def test_mule_prevalence(
    full_run_cache: Callable[[int], tuple[SimOutput, float]], level: int
) -> None:
    out, _ = full_run_cache(level)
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
