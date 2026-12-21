"""Property-based invariant tests for the simulator (09 Test plan)."""

from __future__ import annotations

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from mulegraph import truth
from mulegraph.sim import SimConfig, World
from tests.sim.test_simulator import _check_balances_never_negative, _check_taint_conservation


@settings(
    max_examples=5,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
@given(
    seed=st.integers(min_value=1, max_value=10_000),
    level=st.integers(min_value=1, max_value=5),
)
def test_simulator_invariants(seed: int, level: int) -> None:
    """For any seed and level: balances >= 0, taint conserved, complaints 1-72h after payment."""
    cfg = SimConfig.for_level(
        level,
        seed=seed,
        n_accounts=300,
        n_banks=6,
        n_rings=2,
        days=10,
    )
    out = World(cfg).run()

    _check_balances_never_negative(out.accounts, out.payments)

    tr = truth.Truth(
        accounts=out.acc_truth,
        payments=out.pay_truth,
        ledger=out.ledger_df,
    )
    _check_taint_conservation(tr, out.payments)

    if not out.complaints.empty:
        merged = out.complaints.merge(
            out.payments[["txn_id", "ts", "amount_paise"]],
            on="txn_id",
            suffixes=("", "_pay"),
        )
        delay_h = (merged["reported_at"] - merged["ts"]).dt.total_seconds() / 3600.0
        assert (delay_h >= 0.99).all()
        assert (delay_h <= 72.01).all()
        assert (merged["amount_paise"] == merged["amount_paise_pay"]).all()
