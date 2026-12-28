"""Hypothesis property-based safety tests for any simulator seed and config (#35)."""

from __future__ import annotations

import pandas as pd
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from mulegraph.days import day_of
from mulegraph.sim import SimConfig, World
from mulegraph.sim.config import CONFIGS_DIR


def _check_non_negative_balances(out) -> None:
    balances = dict(
        zip(
            out.accounts["account_id"],
            out.accounts["initial_balance_paise"],
            strict=True,
        )
    )
    assert all(b >= 0 for b in balances.values())

    ordered = out.payments.sort_values(["ts", "txn_id"], kind="mergesort")
    for row in ordered.itertuples(index=False):
        balances[row.src_account] -= int(row.amount_paise)
        balances[row.dst_account] += int(row.amount_paise)
        assert balances[row.src_account] >= 0, (
            f"Negative balance on {row.src_account} at txn {row.txn_id}"
        )


def _check_taint_conservation(out, *, require_scams: bool = False) -> None:
    pay = out.payments.merge(out.truth.payments, on="txn_id", validate="one_to_one")
    scam_pay = pay[pay["scam_case_id"].notna()].sort_values(["ts", "txn_id"], kind="mergesort")
    if require_scams:
        assert not scam_pay.empty
    if scam_pay.empty:
        return

    roles = out.truth.accounts.set_index("account_id")["role"].to_dict()
    by_txn = {
        int(tid): grp
        for tid, grp in out.truth.ledger.sort_values(["ts", "txn_id"]).groupby("txn_id")
    }
    held: dict[tuple[str, str], int] = {}
    stolen: dict[str, int] = {}
    cashed: dict[str, int] = {}

    for row in scam_pay.itertuples(index=False):
        cid = str(row.scam_case_id)
        if roles[row.src_account] == "victim":
            stolen[cid] = stolen.get(cid, 0) + int(row.amount_paise)
        if row.channel == "P2M" or str(row.dst_account).startswith("CASH_"):
            cashed[cid] = cashed.get(cid, 0) + int(row.amount_paise)
        for lr in by_txn[int(row.txn_id)].itertuples(index=False):
            held[(str(lr.scam_case_id), str(lr.account_id))] = int(lr.held_after_paise)
        cur_held = sum(v for (c, _), v in held.items() if c == cid)
        assert stolen.get(cid, 0) == cur_held + cashed.get(cid, 0)


def _check_opened_and_valid_days(out, days: int) -> None:
    opened = dict(zip(out.accounts["account_id"], out.accounts["opened_at"], strict=True))
    for row in out.payments.itertuples(index=False):
        assert row.ts >= opened[row.src_account]
        assert row.ts >= opened[row.dst_account]
        assert 1 <= day_of(row.ts, n_days=days) <= days


def _check_complaints_delay(out, *, require_complaints: bool = False) -> None:
    if require_complaints:
        assert not out.complaints.empty
    if out.complaints.empty:
        return
    merged = out.complaints.merge(
        out.payments[["txn_id", "ts", "src_account", "amount_paise"]],
        on="txn_id",
        validate="one_to_one",
    )
    assert len(merged) == len(out.complaints)
    assert (merged["victim_account"] == merged["src_account"]).all()
    assert (merged["amount_paise_x"] == merged["amount_paise_y"]).all()
    delays = merged["reported_at"] - merged["ts"]
    assert ((delays >= pd.Timedelta(hours=1)) & (delays <= pd.Timedelta(hours=72))).all()


@settings(
    max_examples=30,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
@given(
    seed=st.integers(min_value=0, max_value=100_000),
    level=st.integers(min_value=1, max_value=5),
    n_banks=st.integers(min_value=2, max_value=8),
    n_accounts=st.integers(min_value=40, max_value=200),
    days=st.integers(min_value=1, max_value=16),
)
def test_simulator_invariants_for_any_seed(
    seed: int, level: int, n_banks: int, n_accounts: int, days: int
) -> None:
    cfg = SimConfig.from_yaml(
        CONFIGS_DIR / "level3.yaml",
        seed=seed,
        level=level,
        n_banks=n_banks,
        n_accounts=n_accounts,
        days=days,
    )
    out = World(cfg).run()

    _check_non_negative_balances(out)
    _check_taint_conservation(out)
    _check_opened_and_valid_days(out, days)
    _check_complaints_delay(out)


@settings(
    max_examples=15,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
@given(
    seed=st.integers(min_value=0, max_value=100_000),
    level=st.integers(min_value=1, max_value=5),
    n_banks=st.integers(min_value=2, max_value=8),
    n_accounts=st.integers(min_value=100, max_value=200),
    days=st.integers(min_value=8, max_value=16),
)
def test_simulator_conservation_and_complaints_with_gangs(
    seed: int, level: int, n_banks: int, n_accounts: int, days: int
) -> None:
    cfg = SimConfig.from_yaml(
        CONFIGS_DIR / "level3.yaml",
        seed=seed,
        level=level,
        n_banks=n_banks,
        n_accounts=n_accounts,
        days=days,
    )
    out = World(cfg).run()

    _check_non_negative_balances(out)
    _check_taint_conservation(out, require_scams=True)
    _check_opened_and_valid_days(out, days)
    _check_complaints_delay(out, require_complaints=True)
