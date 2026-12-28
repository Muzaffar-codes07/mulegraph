"""Hypothesis property-based safety tests for any simulator seed and config (#35)."""

from __future__ import annotations

import pandas as pd
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from mulegraph.days import day_of
from mulegraph.sim import SimConfig, World
from mulegraph.sim.config import CONFIGS_DIR


def _check_balances_and_taint_conservation(out, *, require_scams: bool = False) -> None:
    balances = dict(
        zip(
            out.accounts["account_id"],
            out.accounts["initial_balance_paise"],
            strict=True,
        )
    )
    assert all(b >= 0 for b in balances.values())

    pay = out.payments.merge(out.truth.payments, on="txn_id", validate="one_to_one")
    ordered = pay.sort_values(["ts", "txn_id"], kind="mergesort")
    scam_rows = ordered[ordered["scam_case_id"].notna()]
    if require_scams:
        assert not scam_rows.empty

    roles = out.truth.accounts.set_index("account_id")["role"].to_dict()
    by_txn = {
        int(tid): grp
        for tid, grp in out.truth.ledger.sort_values(["ts", "txn_id"]).groupby("txn_id")
    }
    held: dict[tuple[str, str], int] = {}
    held_by_acc: dict[str, int] = {}
    stolen: dict[str, int] = {}
    cashed: dict[str, int] = {}

    for row in ordered.itertuples(index=False):
        balances[row.src_account] -= int(row.amount_paise)
        balances[row.dst_account] += int(row.amount_paise)
        assert balances[row.src_account] >= 0, (
            f"Negative balance on {row.src_account} at txn {row.txn_id}"
        )

        if pd.notna(row.scam_case_id):
            cid = str(row.scam_case_id)
            if roles[row.src_account] == "victim":
                stolen[cid] = stolen.get(cid, 0) + int(row.amount_paise)
            if row.channel == "P2M" or str(row.dst_account).startswith("CASH_"):
                cashed[cid] = cashed.get(cid, 0) + int(row.amount_paise)
            for lr in by_txn[int(row.txn_id)].itertuples(index=False):
                key = (str(lr.scam_case_id), str(lr.account_id))
                old = held.get(key, 0)
                new = int(lr.held_after_paise)
                held[key] = new
                held_by_acc[key[1]] = held_by_acc.get(key[1], 0) + (new - old)
            cur_held = sum(v for (c, _), v in held.items() if c == cid)
            assert stolen.get(cid, 0) == cur_held + cashed.get(cid, 0)

        # Clean spending must never dip into held scam money on any payment.
        assert held_by_acc.get(row.src_account, 0) <= balances[row.src_account], (
            f"{row.src_account} spent stolen money as clean at txn {row.txn_id}"
        )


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
    pay_with_truth = out.payments[["txn_id", "ts", "src_account", "amount_paise"]].merge(
        out.truth.payments[["txn_id", "scam_case_id"]],
        on="txn_id",
        validate="one_to_one",
    )
    merged = out.complaints.merge(pay_with_truth, on="txn_id", validate="one_to_one")
    roles = out.truth.accounts.set_index("account_id")["role"].to_dict()

    assert len(merged) == len(out.complaints)
    assert merged["scam_case_id"].notna().all()
    assert (merged["src_account"].map(roles) == "victim").all()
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

    _check_balances_and_taint_conservation(out)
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

    _check_balances_and_taint_conservation(out, require_scams=True)
    _check_opened_and_valid_days(out, days)
    _check_complaints_delay(out, require_complaints=True)


@settings(
    max_examples=8,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
@given(
    seed=st.integers(min_value=0, max_value=100_000),
    level=st.integers(min_value=1, max_value=5),
    n_banks=st.integers(min_value=2, max_value=8),
    n_accounts=st.integers(min_value=150, max_value=220),
)
def test_simulator_invariants_over_full_45_days(
    seed: int, level: int, n_banks: int, n_accounts: int
) -> None:
    cfg = SimConfig.from_yaml(
        CONFIGS_DIR / "level3.yaml",
        seed=seed,
        level=level,
        n_banks=n_banks,
        n_accounts=n_accounts,
        days=45,
    )
    out = World(cfg).run()

    _check_balances_and_taint_conservation(out, require_scams=True)
    _check_opened_and_valid_days(out, 45)
    _check_complaints_delay(out, require_complaints=True)
