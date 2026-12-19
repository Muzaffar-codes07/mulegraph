"""Innocent look-alike behaviours (FR-SIM-04).

Creates legitimate high-fan-in / rapid-pass-through / burst accounts that resemble mules:
1. Shopkeepers forwarding daily collections to a supplier.
2. Festival / society collection pools (many small payments in, one large out).
3. Group bill-splitting.
4. Salary-day bursts of transfers to family/landlord.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from mulegraph.sim.personas import Population


@dataclass(frozen=True)
class LookalikePlan:
    """Indices of innocent look-alike accounts grouped by pattern."""

    all_indices: np.ndarray
    shop_forwarders: np.ndarray
    festival_collectors: np.ndarray
    bill_splitters: np.ndarray
    salary_bursters: np.ndarray


def select_lookalikes(
    pop: Population,
    target_count: int,
    excluded: set[int],
    rng: np.random.Generator,
) -> LookalikePlan:
    """Select at least target_count innocent accounts across the four patterns."""
    # Prefer appropriate personas for each pattern while never picking excluded (gang/mule) accounts
    shops = np.array([i for i in pop.shopkeeper_idx if i not in excluded], dtype=np.int64)
    salaried = np.array([i for i in pop.salaried_idx if i not in excluded], dtype=np.int64)
    students = np.array([i for i in pop.student_idx if i not in excluded], dtype=np.int64)

    n_each = max(1, (target_count + 3) // 4)

    def pick(pool: np.ndarray, k: int, fallback: np.ndarray) -> np.ndarray:
        if len(pool) >= k:
            return rng.choice(pool, size=k, replace=False)
        extra_pool = np.array([i for i in fallback if i not in set(pool.tolist())], dtype=np.int64)
        need = min(k - len(pool), len(extra_pool))
        if need > 0:
            return np.concatenate([pool, rng.choice(extra_pool, size=need, replace=False)])
        return pool

    used: set[int] = set(excluded)
    all_reg = np.array([i for i in range(pop.n_regular) if i not in used], dtype=np.int64)

    shop_fwd = pick(shops, n_each, all_reg)
    used.update(int(x) for x in shop_fwd)

    sal_rem = np.array([i for i in salaried if i not in used], dtype=np.int64)
    all_rem = np.array([i for i in range(pop.n_regular) if i not in used], dtype=np.int64)
    festival = pick(sal_rem, n_each, all_rem)
    used.update(int(x) for x in festival)

    stu_rem = np.array([i for i in students if i not in used], dtype=np.int64)
    all_rem = np.array([i for i in range(pop.n_regular) if i not in used], dtype=np.int64)
    splitters = pick(stu_rem, n_each, all_rem)
    used.update(int(x) for x in splitters)

    sal_rem = np.array([i for i in salaried if i not in used], dtype=np.int64)
    all_rem = np.array([i for i in range(pop.n_regular) if i not in used], dtype=np.int64)
    bursters = pick(sal_rem, n_each, all_rem)
    used.update(int(x) for x in bursters)

    all_la = np.concatenate([shop_fwd, festival, splitters, bursters])
    return LookalikePlan(
        all_indices=all_la,
        shop_forwarders=shop_fwd,
        festival_collectors=festival,
        bill_splitters=splitters,
        salary_bursters=bursters,
    )
