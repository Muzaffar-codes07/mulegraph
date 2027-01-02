"""Tests for the core payment simulator (#29 / B03)."""

from __future__ import annotations

from pathlib import Path

import pytest

from mulegraph import io
from mulegraph.days import day_of
from mulegraph.sim import SimConfig, World
from mulegraph.sim.__main__ import main as sim_main


def test_sim_config_reads_yaml_and_seed_wins() -> None:
    yaml_path = Path("configs/sim/level3.yaml")
    cfg = SimConfig.from_yaml(yaml_path, seed=7, toy=True)
    assert cfg.level == 3
    assert cfg.seed == 7
    assert cfg.n_accounts == 200
    assert cfg.toy is True

    cfg_lvl = SimConfig.for_level(3, seed=99)
    assert cfg_lvl.seed == 99
    assert cfg_lvl.n_accounts == 20_000
    assert cfg_lvl.n_banks == 8


def test_accounts_banks_and_cash_sinks() -> None:
    cfg = SimConfig.for_level(3, seed=42, toy=True)
    out = World(cfg).run()
    assert len(out.accounts) == 200
    sinks = out.accounts[out.accounts["persona"] == "cash_sink"]
    assert set(sinks["account_id"]) == {"CASH_A", "CASH_B", "CASH_C", "CASH_D"}
    assert (sinks["initial_balance_paise"] == 0).all()

    cfg8 = SimConfig.for_level(3, seed=42, n_accounts=100, n_banks=8, days=3)
    out8 = World(cfg8).run()
    sinks8 = out8.accounts[out8.accounts["persona"] == "cash_sink"]
    assert len(sinks8) == 8
    assert set(sinks8["bank_id"]) == set(io.BANKS)


@pytest.mark.parametrize("seed", [7, 42, 123])
def test_balances_never_negative(seed: int) -> None:
    cfg = SimConfig.for_level(3, seed=seed, toy=True)
    out = World(cfg).run()
    assert not out.payments.empty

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


def test_no_payment_before_opened_at_and_valid_days() -> None:
    cfg = SimConfig.for_level(3, seed=42, toy=True)
    out = World(cfg).run()
    opened = dict(zip(out.accounts["account_id"], out.accounts["opened_at"], strict=True))

    for row in out.payments.itertuples(index=False):
        assert row.ts >= opened[row.src_account]
        assert row.ts >= opened[row.dst_account]
        assert 1 <= day_of(row.ts, n_days=cfg.days) <= cfg.days


@pytest.mark.parametrize("level", [1, 2, 3, 4, 5])
def test_determinism(tmp_path: Path, level: int) -> None:
    dir_a = tmp_path / "run_a"
    dir_b = tmp_path / "run_b"

    World(SimConfig.for_level(level, seed=42, toy=True)).run().write(dir_a)
    World(SimConfig.for_level(level, seed=42, toy=True)).run().write(dir_b)

    for fname in (
        "accounts.parquet",
        "payments.parquet",
        "complaints.parquet",
        "accounts_truth.parquet",
        "payments_truth.parquet",
        "taint_ledger.parquet",
        "meta.json",
    ):
        assert (dir_a / fname).read_bytes() == (dir_b / fname).read_bytes()


def test_different_seeds_and_cli_write(tmp_path: Path) -> None:
    dir42 = tmp_path / "toy_seed42"
    dir7 = tmp_path / "toy_seed7"

    assert sim_main(["run", "--level", "3", "--seed", "42", "--toy", "--out", str(dir42)]) == 0
    assert sim_main(["run", "--level", "3", "--seed", "7", "--toy", "--out", str(dir7)]) == 0

    ds42 = io.read_dataset(dir42)
    ds7 = io.read_dataset(dir7)

    assert len(ds42.accounts) == 200
    assert len(ds7.accounts) == 200
    assert ds42.meta.seed == 42
    assert ds7.meta.seed == 7
    assert not ds42.payments.equals(ds7.payments)


def test_sim_config_validation_and_paths() -> None:
    with pytest.raises(FileNotFoundError):
        SimConfig.for_level(6)

    base = SimConfig.for_level(3, seed=42, toy=False)
    assert base.default_out_dir() == Path("data/sim/level3_seed42")
    toy_cfg = SimConfig.for_level(3, seed=42, toy=True)
    assert toy_cfg.default_out_dir() == Path("data/sim/toy_seed42")

    bad_overrides = [
        {"level": 0},
        {"n_banks": 9},
        {"days": 0},
        {"n_accounts": 4, "n_banks": 4},
        {"camouflage": 1.5},
        {"delay_median_min": 0.0},
        {"hops_min": 4, "hops_max": 2},
        {"split_min_paise": 600_000, "split_cap_paise": 500_000},
        {"mule_age_min_days": 10, "mule_age_max_days": None},
        {"mule_age_min_days": 30, "mule_age_max_days": 10},
    ]
    for overrides in bad_overrides:
        with pytest.raises(ValueError):
            SimConfig.from_yaml(Path("configs/sim/level3.yaml"), **overrides)
