"""Core payment world: accounts, opening dates, balances, and hourly payment loop."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from mulegraph import io
from mulegraph.days import day_bounds
from mulegraph.sim.banks import active_banks, cash_sink_id
from mulegraph.sim.config import SimConfig

HOUR_US = 3_600 * 1_000_000
DAY_US = 24 * HOUR_US

# Regular account personas and initial balance ranges in paise (04 TRD).
REGULAR_PERSONAS = ("student", "salaried", "shopkeeper", "elderly", "merchant")
PERSONA_WEIGHTS = (0.25, 0.35, 0.15, 0.15, 0.10)
BALANCE_RANGE_PAISE: dict[str, tuple[int, int]] = {
    "student": (100_000, 1_500_000),
    "salaried": (1_500_000, 12_000_000),
    "shopkeeper": (1_000_000, 10_000_000),
    "elderly": (1_000_000, 8_000_000),
    "merchant": (2_000_000, 20_000_000),
}


def _ts_to_us(ts: pd.Timestamp) -> int:
    return int(ts.to_datetime64().astype("datetime64[us]").astype(np.int64))


def _git_commit() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        return out.strip() or "unknown"
    except Exception:
        return "unknown"


def _empty_complaints() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "complaint_id": pd.Series(dtype="object"),
            "victim_account": pd.Series(dtype="object"),
            "txn_id": pd.Series(dtype="int64"),
            "amount_paise": pd.Series(dtype="int64"),
            "reported_at": pd.Series(dtype="datetime64[us]"),
        }
    )


@dataclass(frozen=True)
class SimOutput:
    """Validated simulator tables ready to write through mulegraph.io."""

    accounts: pd.DataFrame
    payments: pd.DataFrame
    meta: io.Meta

    def write(self, out_dir: Path) -> Path:
        out = Path(out_dir)
        io.write_table(self.accounts, out, io.ACCOUNTS)
        io.write_table(self.payments, out, io.PAYMENTS)
        io.write_table(_empty_complaints(), out, io.COMPLAINTS)
        self.meta.write(out)
        return out


class World:
    """Agent-free core payment simulator with non-negative balances and opening-date checks."""

    def __init__(self, cfg: SimConfig) -> None:
        self.cfg = cfg

    def run(self) -> SimOutput:
        cfg = self.cfg
        rng = np.random.default_rng(cfg.seed)
        banks = active_banks(cfg.n_banks)
        start_ts = pd.Timestamp(cfg.start)
        start_us = _ts_to_us(start_ts)

        n_sinks = len(banks)
        n_reg = cfg.n_accounts - n_sinks

        # Build regular accounts + one CASH_* sink per active bank
        reg_ids = [f"A{i + 1:06d}" for i in range(n_reg)]
        sink_ids = [cash_sink_id(b) for b in banks]
        account_ids = reg_ids + sink_ids

        reg_banks = rng.choice(banks, size=n_reg, replace=True)
        bank_ids = np.concatenate([reg_banks, np.asarray(banks, dtype=object)])

        reg_personas = rng.choice(REGULAR_PERSONAS, size=n_reg, p=PERSONA_WEIGHTS, replace=True)
        personas = np.concatenate([reg_personas, np.full(n_sinks, "cash_sink", dtype=object)])

        # ~10% of regular accounts open during the first half of the simulation
        opened_at_us = np.full(cfg.n_accounts, start_us, dtype=np.int64)
        n_mid = max(1, n_reg // 10)
        mid_days = rng.integers(1, max(2, cfg.days // 2 + 1), size=n_reg, dtype=np.int64)
        pre_days = rng.integers(1, 730, size=n_reg, dtype=np.int64)
        is_mid = rng.random(n_reg) < (n_mid / n_reg)
        opened_at_us[:n_reg] = np.where(
            is_mid,
            start_us + mid_days * DAY_US,
            start_us - pre_days * DAY_US,
        )

        initial_balances = np.zeros(cfg.n_accounts, dtype=np.int64)
        for i in range(n_reg):
            lo, hi = BALANCE_RANGE_PAISE[str(reg_personas[i])]
            # Whole rupees in paise
            initial_balances[i] = int(rng.integers(lo // 100, hi // 100 + 1)) * 100

        accounts_df = pd.DataFrame(
            {
                "account_id": account_ids,
                "bank_id": bank_ids.astype(str),
                "persona": personas.astype(str),
                "opened_at": pd.to_datetime(opened_at_us, unit="us"),
                "initial_balance_paise": initial_balances,
            }
        )

        sink_idx_by_bank = {b: n_reg + idx for idx, b in enumerate(banks)}
        merchant_idx = np.flatnonzero((reg_personas == "merchant") | (reg_personas == "shopkeeper"))
        non_sink_idx = np.arange(n_reg, dtype=np.int64)

        balances = initial_balances.copy()
        p_txn: list[int] = []
        p_ts: list[int] = []
        p_src: list[int] = []
        p_dst: list[int] = []
        p_amt: list[int] = []
        p_ch: list[str] = []
        txn_id = 1

        hourly_mean = (n_reg * cfg.daily_txns_per_account) / 24.0
        for day in range(1, cfg.days + 1):
            day_start, _day_end = day_bounds(day, n_days=cfg.days)
            day_start_us = _ts_to_us(day_start)

            for hour in range(24):
                h_start_us = day_start_us + hour * HOUR_US
                n_draws = int(rng.poisson(hourly_mean))
                if n_draws == 0:
                    continue

                # Offset >= 1 second so Day 1 hour 0 never lands at exact 00:00:00
                sec_offsets = rng.integers(1, 3600, size=n_draws, dtype=np.int64) * 1_000_000
                order = np.argsort(sec_offsets, kind="mergesort")
                srcs = rng.choice(non_sink_idx, size=n_draws, replace=True)
                p2p_dsts = rng.choice(non_sink_idx, size=n_draws, replace=True)
                p2m_dsts = (
                    rng.choice(merchant_idx, size=n_draws, replace=True)
                    if len(merchant_idx)
                    else p2p_dsts
                )
                rolls = rng.random(n_draws)
                raw_amts = (
                    np.round(rng.lognormal(mean=np.log(45_000), sigma=0.90, size=n_draws) / 100.0)
                    * 100
                ).astype(np.int64)
                raw_amts = np.clip(raw_amts, 5_000, 1_000_000)

                for i in order:
                    ts_us = h_start_us + int(sec_offsets[i])
                    src = int(srcs[i])
                    if ts_us < opened_at_us[src]:
                        continue

                    r = float(rolls[i])
                    if r < cfg.cashout_share:
                        dst = sink_idx_by_bank[str(bank_ids[src])]
                        ch = "ATM_CASHOUT"
                    elif r < cfg.cashout_share + cfg.p2m_share:
                        dst = int(p2m_dsts[i])
                        ch = "P2M"
                    else:
                        dst = int(p2p_dsts[i])
                        ch = "P2P"

                    if src == dst or ts_us < opened_at_us[dst]:
                        continue

                    avail = int(balances[src])
                    if avail < 100:
                        continue
                    amt = min(int(raw_amts[i]), avail)

                    balances[src] -= amt
                    balances[dst] += amt
                    p_txn.append(txn_id)
                    p_ts.append(ts_us)
                    p_src.append(src)
                    p_dst.append(dst)
                    p_amt.append(amt)
                    p_ch.append(ch)
                    txn_id += 1

        id_arr = np.asarray(account_ids, dtype=object)
        src_arr = np.asarray(p_src, dtype=np.int64)
        dst_arr = np.asarray(p_dst, dtype=np.int64)
        payments_df = pd.DataFrame(
            {
                "txn_id": np.asarray(p_txn, dtype=np.int64),
                "ts": pd.to_datetime(np.asarray(p_ts, dtype=np.int64), unit="us"),
                "src_account": id_arr[src_arr],
                "dst_account": id_arr[dst_arr],
                "amount_paise": np.asarray(p_amt, dtype=np.int64),
                "channel": np.asarray(p_ch, dtype=object),
                "src_bank": bank_ids[src_arr].astype(str),
                "dst_bank": bank_ids[dst_arr].astype(str),
            }
        )

        end_ts = start_ts + pd.Timedelta(days=cfg.days)
        meta = io.Meta(
            level=cfg.level,
            seed=cfg.seed,
            start_ts=start_ts.isoformat(),
            end_ts=end_ts.isoformat(),
            n_accounts=len(accounts_df),
            n_payments=len(payments_df),
            n_rings=0,
            git_commit=_git_commit(),
        )
        return SimOutput(accounts=accounts_df, payments=payments_df, meta=meta)
