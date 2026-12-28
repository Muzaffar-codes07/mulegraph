"""Core payment world: accounts, persona daily habits, and non-negative balances."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from mulegraph import io
from mulegraph.days import day_bounds
from mulegraph.sim.complaints import build_complaints
from mulegraph.sim.config import SimConfig
from mulegraph.sim.gangs import MULE_HANDOVER_KEEP_PAISE, GangPlanner, PlannedHop
from mulegraph.sim.ledger import TaintLedger
from mulegraph.sim.lookalikes import LookalikeEvent, LookalikePlanner
from mulegraph.sim.personas import (
    DAY_US,
    HOUR_US,
    HOUR_WEIGHTS,
    PERSONA_SPEND_PAISE,
    Population,
    build_population,
    scheduled_habit_events_for_hour,
)
from mulegraph.truth import Truth, write_truth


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


@dataclass(frozen=True)
class SimOutput:
    """Validated simulator tables ready to write through mulegraph.io and mulegraph.truth."""

    accounts: pd.DataFrame
    payments: pd.DataFrame
    complaints: pd.DataFrame
    truth: Truth
    meta: io.Meta

    def write(self, out_dir: Path) -> Path:
        out = Path(out_dir)
        io.write_table(self.accounts, out, io.ACCOUNTS)
        io.write_table(self.payments, out, io.PAYMENTS)
        io.write_table(self.complaints, out, io.COMPLAINTS)
        write_truth(self.truth, out)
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

        ledger = TaintLedger(pop.account_ids)
        planner = GangPlanner.create(pop, ledger, cfg.days, start_us, rng, level=cfg.level)
        # Build accounts_df and balances after GangPlanner adjusts mule ages and initial balances.
        accounts_df = pd.DataFrame(
            {
                "account_id": pop.account_ids,
                "bank_id": pop.bank_ids.astype(str),
                "persona": pop.personas.astype(str),
                "opened_at": pd.to_datetime(pop.opened_at_us, unit="us"),
                "initial_balance_paise": pop.initial_balances,
            }
        )
        balances = pop.initial_balances.copy()

        dormant_mules = {idx for idx, src in planner.mule_sources.items() if src == "dormant"}
        sold_recruited = {
            idx: planner.mule_recruited_us[idx]
            for idx, src in planner.mule_sources.items()
            if src == "sold"
        }
        pre_spend_events: dict[tuple[int, int], list[tuple[int, int, int]]] = {}
        end_us = start_us + cfg.days * DAY_US
        for idx, src in planner.mule_sources.items():
            if src == "dormant":
                continue
            rec_us = planner.mule_recruited_us[idx]
            win_start = max(start_us, int(pop.opened_at_us[idx]), rec_us - 12 * DAY_US)
            win_end = rec_us - HOUR_US
            if win_end <= win_start:
                continue
            keep_target = MULE_HANDOVER_KEEP_PAISE[src]
            first_day = int((win_start - start_us) // DAY_US) + 1
            last_day = int((win_end - start_us) // DAY_US) + 1
            for d in range(first_day, last_day + 1):
                day_base = start_us + (d - 1) * DAY_US
                for hour in (9, 11, 13, 15, 17, 19, 21):
                    ts_us = day_base + hour * HOUR_US + int(rng.integers(60, 3540)) * 1_000_000
                    if win_start <= ts_us <= win_end and ts_us < end_us:
                        pre_spend_events.setdefault((d, hour), []).append((ts_us, idx, keep_target))
        for bucket in pre_spend_events.values():
            bucket.sort(key=lambda item: item[0])

        n_mules = sum(1 for r in ledger.roles if r in ("mule_l1", "mule_l2", "cashout"))
        lookalikes = LookalikePlanner.create(pop, ledger, n_mules, cfg.days, start_us, rng)
        lookalike_mask = np.array([r == "lookalike" for r in ledger.roles], dtype=bool)
        cash_sink_set = set(pop.cash_sink_idx.values())
        p_txn: list[int] = []
        p_ts: list[int] = []
        p_src: list[int] = []
        p_dst: list[int] = []
        p_amt: list[int] = []
        p_ch: list[str] = []
        txn_id = 1

        def record_txn(ts_us: int, src: int, dst: int, amt: int, ch: str) -> int:
            nonlocal txn_id
            cur = txn_id
            balances[src] -= amt
            balances[dst] += amt
            p_txn.append(cur)
            p_ts.append(ts_us)
            p_src.append(src)
            p_dst.append(dst)
            p_amt.append(amt)
            p_ch.append(ch)
            txn_id += 1
            return cur

        def _allows_normal(acc: int, ts_us: int) -> bool:
            if acc in dormant_mules:
                return False
            rec_us = sold_recruited.get(acc)
            if rec_us is not None and ts_us >= rec_us:
                days_since = (ts_us - rec_us) / DAY_US
                if days_since >= 5.0 or float(rng.random()) >= 0.5**days_since:
                    return False
            return True

        def exec_payment(ts_us: int, src: int, dst: int, raw_amt: int, ch: str) -> None:
            if src == dst:
                return
            if ts_us < pop.opened_at_us[src] or ts_us < pop.opened_at_us[dst]:
                return
            if not _allows_normal(src, ts_us) or not _allows_normal(dst, ts_us):
                return
            # Normal life spends clean money only so mules do not leak case taint to friends.
            avail = int(balances[src]) - ledger.tainted_total(src)
            if avail < 100:
                return
            amt = min(raw_amt, avail)
            record_txn(ts_us, src, dst, amt, ch)
            ledger.record_clean_payment()

        def exec_pre_spend(ts_us: int, acc: int, keep_paise: int) -> None:
            if ts_us < pop.opened_at_us[acc]:
                return
            clean = int(balances[acc]) - ledger.tainted_total(acc)
            excess = clean - keep_paise
            if excess < int(min_amt[acc]):
                return
            persona_hi = min(PERSONA_SPEND_PAISE[str(pop.personas[acc])][1], 500_000)
            lo_draw = max(int(min_amt[acc]), persona_hi // 2)
            raw_amt = int(rng.integers(lo_draw // 100, persona_hi // 100 + 1)) * 100
            amt = min(raw_amt, (excess // 100) * 100, persona_hi)
            if amt < int(min_amt[acc]):
                return
            roll = float(rng.random())
            if roll < 0.35:
                dst = pop.cash_sink_idx[str(pop.bank_ids[acc])]
                ch = "ATM_CASHOUT"
            elif roll < 0.70:
                dst = int(pop.p2m_contacts[acc, int(rng.integers(0, pop.p2m_contacts.shape[1]))])
                ch = "P2M"
            else:
                dst = int(pop.p2p_contacts[acc, int(rng.integers(0, pop.p2p_contacts.shape[1]))])
                ch = "P2P"
            exec_payment(ts_us, acc, dst, amt, ch)

        def exec_gang_hop(hop: PlannedHop) -> None:
            if hop.kind == "theft":
                raw_clean = ledger.clean_balances(balances)
                victim_bals = np.where(lookalike_mask, -1, raw_clean)
                min_theft = planner.min_theft_paise(hop.scam_type)
                src = planner.pick_victim(
                    victim_bals,
                    max(hop.amount_paise, min_theft),
                    scam_type=hop.scam_type,
                    case_id=hop.case_id,
                )
                if src is None or src == hop.dst:
                    return
                if hop.ts_us < pop.opened_at_us[src] or hop.ts_us < pop.opened_at_us[hop.dst]:
                    return
                avail = int(raw_clean[src])
                if avail < min_theft:
                    return
                amt = min(hop.amount_paise, avail)
                if amt < 100:
                    return
                tid = record_txn(hop.ts_us, src, hop.dst, amt, hop.channel)
                ledger.record_theft(hop.case_id, src, hop.dst, tid, hop.ts_us, amt)
                planner.enqueue_followup(hop, amt)
                return

            if hop.src == hop.dst:
                return
            if hop.ts_us < pop.opened_at_us[hop.src] or hop.ts_us < pop.opened_at_us[hop.dst]:
                return
            held = ledger.held_for(hop.src, hop.case_id)
            amt = min(hop.amount_paise, held, int(balances[hop.src]))
            if amt < 100:
                return
            tid = record_txn(hop.ts_us, hop.src, hop.dst, amt, hop.channel)
            is_cashout = hop.channel == "P2M" or hop.dst in cash_sink_set
            ledger.record_transfer(
                hop.case_id, hop.src, hop.dst, tid, hop.ts_us, amt, is_cashout=is_cashout
            )

        daily_base = n_reg * cfg.daily_txns_per_account
        n_p2p_cols = pop.p2p_contacts.shape[1]
        n_p2m_cols = pop.p2m_contacts.shape[1]

        def _allows_habit(ev: tuple[int, int, int, int, str]) -> bool:
            ev_ts, src, dst, _amt, ch = ev
            if src in dormant_mules or dst in dormant_mules:
                return False
            if src in sold_recruited and ev_ts >= sold_recruited[src]:
                return False
            if dst in sold_recruited and ev_ts >= sold_recruited[dst]:
                return False
            # Skip lump-sum inflows (salary/pension/pocket money) too close to recruitment
            # or when a student mule already holds enough clean money, so balances stay
            # small without oversized pre-recruitment withdrawals.
            rec_us = planner.mule_recruited_us.get(dst)
            if rec_us is not None and ch in ("SALARY", "PENSION", "P2P"):
                src_type = planner.mule_sources.get(dst)
                lead = 12 * DAY_US if src_type == "student" else 6 * DAY_US
                if 0 <= rec_us - ev_ts < lead:
                    return False
                if src_type == "student" and ev_ts < rec_us and balances[dst] >= 200_000:
                    return False
            return True

        for day in range(1, cfg.days + 1):
            day_start, _day_end = day_bounds(day, n_days=cfg.days)
            day_start_us = _ts_to_us(day_start)

            for hour in range(24):
                h_start_us = day_start_us + hour * HOUR_US
                raw_habits = scheduled_habit_events_for_hour(day, hour, h_start_us, pop, rng)
                habit_events = [ev for ev in raw_habits if _allows_habit(ev)]
                spend_events = pre_spend_events.pop((day, hour), [])
                gang_events = planner.pop_hour_events(day, hour)
                look_events: list[LookalikeEvent] = lookalikes.pop_hour_events(day, hour)
                h_idx = 0
                d_idx = 0
                g_idx = 0
                l_idx = 0

                def flush_scheduled_before(
                    cutoff_us: int,
                    cur_day: int = day,
                    cur_hour: int = hour,
                    cur_habits: list[tuple[int, int, int, int, str]] = habit_events,
                    cur_spends: list[tuple[int, int, int]] = spend_events,
                    cur_looks: list[LookalikeEvent] = look_events,
                ) -> None:
                    nonlocal h_idx, d_idx, g_idx, l_idx, gang_events
                    cur_len = len(cur_habits)
                    spend_len = len(cur_spends)
                    look_len = len(cur_looks)
                    while True:
                        h_ts = cur_habits[h_idx][0] if h_idx < cur_len else None
                        d_ts = cur_spends[d_idx][0] if d_idx < spend_len else None
                        g_ts = gang_events[g_idx].ts_us if g_idx < len(gang_events) else None
                        l_ts = cur_looks[l_idx].ts_us if l_idx < look_len else None
                        candidates = [
                            t for t in (h_ts, d_ts, g_ts, l_ts) if t is not None and t <= cutoff_us
                        ]
                        if not candidates:
                            break
                        nxt = min(candidates)
                        if g_ts is not None and g_ts == nxt:
                            exec_gang_hop(gang_events[g_idx])
                            g_idx += 1
                            # Newly enqueued same-hour hops are merged in sorted order.
                            same_hour = planner.pop_hour_events(cur_day, cur_hour)
                            if same_hour:
                                gang_events = sorted(
                                    gang_events[g_idx:] + same_hour,
                                    key=lambda h: h.ts_us,
                                )
                                g_idx = 0
                        elif d_ts is not None and d_ts == nxt:
                            exec_pre_spend(*cur_spends[d_idx])
                            d_idx += 1
                        elif l_ts is not None and l_ts == nxt:
                            ev = cur_looks[l_idx]
                            exec_payment(ev.ts_us, ev.src, ev.dst, ev.amount_paise, ev.channel)
                            l_idx += 1
                        elif h_ts is not None:
                            exec_payment(*cur_habits[h_idx])
                            h_idx += 1

                n_draws = int(rng.poisson(daily_base * float(HOUR_WEIGHTS[hour])))
                if n_draws == 0:
                    flush_scheduled_before(h_start_us + HOUR_US)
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
                round_p2p = rng.random(n_draws) < 0.40

                for i in order:
                    ts_us = h_start_us + int(sec_offsets[i])
                    flush_scheduled_before(ts_us)

                    src = int(srcs[i])
                    # Elderly accounts avoid 00:00-05:00 unless rare
                    if hour < 5 and pop.personas[src] == "elderly" and rng.random() < 0.95:
                        continue

                    r = float(rolls[i])
                    amt = int(raw_amts[i])
                    if r < cfg.cashout_share:
                        dst = pop.cash_sink_idx[str(pop.bank_ids[src])]
                        ch = "ATM_CASHOUT"
                    elif r < cfg.cashout_share + cfg.p2m_share:
                        dst = int(p2m_dsts[i])
                        ch = "P2M"
                    else:
                        dst = int(p2p_dsts[i])
                        ch = "P2P"
                        if round_p2p[i] and amt >= 100_000:
                            amt = amt // 100_000 * 100_000

                    exec_payment(ts_us, src, dst, amt, ch)

                flush_scheduled_before(h_start_us + HOUR_US)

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

        complaints_df = build_complaints(ledger.scam_records, pop.account_ids, rng)
        truth_data = ledger.build_truth(p_txn)

        end_ts = start_ts + pd.Timedelta(days=cfg.days)
        meta = io.Meta(
            level=cfg.level,
            seed=cfg.seed,
            start_ts=start_ts.isoformat(),
            end_ts=end_ts.isoformat(),
            n_accounts=len(accounts_df),
            n_payments=len(payments_df),
            n_rings=planner.n_rings,
            git_commit=_git_commit(),
        )
        return SimOutput(
            accounts=accounts_df,
            payments=payments_df,
            complaints=complaints_df,
            truth=truth_data,
            meta=meta,
        )
