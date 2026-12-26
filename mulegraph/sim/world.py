"""Core payment world: accounts, persona daily habits, and non-negative balances."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from mulegraph import io
from mulegraph.days import day_bounds
from mulegraph.sim.config import SimConfig
from mulegraph.sim.personas import (
    HOUR_US,
    HOUR_WEIGHTS,
    PERSONA_SPEND_PAISE,
    Population,
    build_population,
    scheduled_habit_events_for_hour,
)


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
    """Payment simulator with persona habits, recurring contacts, and non-negative balances."""

    def __init__(self, cfg: SimConfig) -> None:
        self.cfg = cfg

    def run(self) -> SimOutput:
        cfg = self.cfg
        rng = np.random.default_rng(cfg.seed)
        start_ts = pd.Timestamp(cfg.start)
        start_us = _ts_to_us(start_ts)

        pop: Population = build_population(
            n_accounts=cfg.n_accounts,
            n_banks=cfg.n_banks,
            days=cfg.days,
            start_us=start_us,
            rng=rng,
        )

        accounts_df = pd.DataFrame(
            {
                "account_id": pop.account_ids,
                "bank_id": pop.bank_ids.astype(str),
                "persona": pop.personas.astype(str),
                "opened_at": pd.to_datetime(pop.opened_at_us, unit="us"),
                "initial_balance_paise": pop.initial_balances,
            }
        )

        n_reg = pop.n_regular
        log_lo = np.array(
            [np.log(PERSONA_SPEND_PAISE[str(p)][0]) for p in pop.personas[:n_reg]],
            dtype=np.float64,
        )
        log_span = (
            np.array(
                [np.log(PERSONA_SPEND_PAISE[str(p)][1]) for p in pop.personas[:n_reg]],
                dtype=np.float64,
            )
            - log_lo
        )
        min_amt = np.array(
            [PERSONA_SPEND_PAISE[str(p)][0] for p in pop.personas[:n_reg]],
            dtype=np.int64,
        )

        balances = pop.initial_balances.copy()
        p_txn: list[int] = []
        p_ts: list[int] = []
        p_src: list[int] = []
        p_dst: list[int] = []
        p_amt: list[int] = []
        p_ch: list[str] = []
        txn_id = 1

        def exec_payment(ts_us: int, src: int, dst: int, raw_amt: int, ch: str) -> None:
            nonlocal txn_id
            if src == dst:
                return
            if ts_us < pop.opened_at_us[src] or ts_us < pop.opened_at_us[dst]:
                return
            avail = int(balances[src])
            if avail < 100:
                return
            amt = min(raw_amt, avail)
            balances[src] -= amt
            balances[dst] += amt
            p_txn.append(txn_id)
            p_ts.append(ts_us)
            p_src.append(src)
            p_dst.append(dst)
            p_amt.append(amt)
            p_ch.append(ch)
            txn_id += 1

        daily_base = n_reg * cfg.daily_txns_per_account
        n_p2p_cols = pop.p2p_contacts.shape[1]
        n_p2m_cols = pop.p2m_contacts.shape[1]

        for day in range(1, cfg.days + 1):
            day_start, _day_end = day_bounds(day, n_days=cfg.days)
            day_start_us = _ts_to_us(day_start)

            for hour in range(24):
                h_start_us = day_start_us + hour * HOUR_US
                habit_events = scheduled_habit_events_for_hour(day, hour, h_start_us, pop, rng)
                h_idx = 0
                h_len = len(habit_events)

                n_draws = int(rng.poisson(daily_base * float(HOUR_WEIGHTS[hour])))
                if n_draws == 0:
                    for ev in habit_events:
                        exec_payment(*ev)
                    continue

                # Offset >= 1 second so Day 1 hour 0 never lands at exact 00:00:00
                sec_offsets = rng.integers(1, 3600, size=n_draws, dtype=np.int64) * 1_000_000
                order = np.argsort(sec_offsets, kind="mergesort")
                srcs = rng.choice(pop.sender_pool, size=n_draws, p=pop.sender_probs, replace=True)

                # Recurring friend/family contacts (95% recurring, 5% occasional random)
                p2p_cols = rng.integers(0, n_p2p_cols, size=n_draws)
                p2p_local = pop.p2p_contacts[srcs, p2p_cols]
                p2p_rand = rng.choice(pop.sender_pool, size=n_draws, replace=True)
                p2p_dsts = np.where(rng.random(n_draws) < 0.95, p2p_local, p2p_rand)

                # Recurring local shops/merchants (92% local, 8% other merchants/shopkeepers)
                p2m_cols = rng.integers(0, n_p2m_cols, size=n_draws)
                p2m_local = pop.p2m_contacts[srcs, p2m_cols]
                p2m_rand = rng.choice(pop.p2m_pool, size=n_draws, p=pop.p2m_probs, replace=True)
                p2m_dsts = np.where(rng.random(n_draws) < 0.92, p2m_local, p2m_rand)

                rolls = rng.random(n_draws)
                u_amt = rng.random(n_draws)
                raw_amts = np.maximum(
                    min_amt[srcs],
                    (np.round(np.exp(log_lo[srcs] + u_amt * log_span[srcs]) / 100.0) * 100).astype(
                        np.int64
                    ),
                )

                for i in order:
                    ts_us = h_start_us + int(sec_offsets[i])
                    while h_idx < h_len and habit_events[h_idx][0] <= ts_us:
                        exec_payment(*habit_events[h_idx])
                        h_idx += 1

                    src = int(srcs[i])
                    # Elderly accounts avoid 00:00-05:00 unless rare
                    if hour < 5 and pop.personas[src] == "elderly" and rng.random() < 0.95:
                        continue

                    r = float(rolls[i])
                    if r < cfg.cashout_share:
                        dst = pop.cash_sink_idx[str(pop.bank_ids[src])]
                        ch = "ATM_CASHOUT"
                    elif r < cfg.cashout_share + cfg.p2m_share:
                        dst = int(p2m_dsts[i])
                        ch = "P2M"
                    else:
                        dst = int(p2p_dsts[i])
                        ch = "P2P"

                    exec_payment(ts_us, src, dst, int(raw_amts[i]), ch)

                while h_idx < h_len:
                    exec_payment(*habit_events[h_idx])
                    h_idx += 1

        id_arr = np.asarray(pop.account_ids, dtype=object)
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
                "src_bank": pop.bank_ids[src_arr].astype(str),
                "dst_bank": pop.bank_ids[dst_arr].astype(str),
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
