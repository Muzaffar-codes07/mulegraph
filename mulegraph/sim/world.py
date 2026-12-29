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
        planner = GangPlanner.create(pop, ledger, cfg.days, start_us, rng, level=cfg.level, cfg=cfg)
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

        dormant_recruited = {
            idx: planner.mule_recruited_us[idx]
            for idx, src in planner.mule_sources.items()
            if src == "dormant"
        }
        student_recruited = {
            idx: planner.mule_recruited_us[idx]
            for idx, src in planner.mule_sources.items()
            if src == "student"
        }
        sold_recruited = {
            idx: planner.mule_recruited_us[idx]
            for idx, src in planner.mule_sources.items()
            if src == "sold"
        }
        cam_target = cfg.camouflage
        high_cam = cam_target > 0.50
        if high_cam:
            student_post_keep = min(1.0, 0.95 + (cam_target - 0.50) * 0.10)
            sold_post_floor = cam_target
            dormant_post_keep = min(1.0, (cam_target - 0.50) * 1.8 + 0.10)
        else:
            student_post_keep = min(1.0, cam_target * 1.9)  # 0.95 at level 3
            sold_post_floor = min(0.85, cam_target * 0.90)  # 0.45 at level 3
            dormant_post_keep = 0.0

        pre_spend_events: dict[tuple[int, int], list[tuple[int, int, int]]] = {}
        end_us = start_us + cfg.days * DAY_US
        for idx, src in planner.mule_sources.items():
            if src == "dormant" or (high_cam and src == "sold"):
                continue
            rec_us = planner.mule_recruited_us[idx]
            win_start = max(start_us, int(pop.opened_at_us[idx]), rec_us - 12 * DAY_US)
            win_end = rec_us - HOUR_US
            if win_end <= win_start:
                continue
            keep_target = MULE_HANDOVER_KEEP_PAISE[src]
            first_day = int((win_start - start_us) // DAY_US) + 1
            last_day = int((win_end - start_us) // DAY_US) + 1
            hours = (12, 17, 20) if src == "student" else (9, 11, 13, 15, 17, 19, 21)
            for d in range(first_day, last_day + 1):
                day_base = start_us + (d - 1) * DAY_US
                for hour in hours:
                    ts_us = day_base + hour * HOUR_US + int(rng.integers(60, 3540)) * 1_000_000
                    if win_start <= ts_us <= win_end and ts_us < end_us:
                        pre_spend_events.setdefault((d, hour), []).append((ts_us, idx, keep_target))
        for bucket in pre_spend_events.values():
            bucket.sort(key=lambda item: item[0])

        n_mules = sum(1 for r in ledger.roles if r in ("mule_l1", "mule_l2", "cashout"))
        lookalikes = LookalikePlanner.create(pop, ledger, n_mules, cfg.days, start_us, rng)
        lookalike_mask = np.array([r == "lookalike" for r in ledger.roles], dtype=bool)
        mule_set = set(planner.mule_sources)
        cash_sink_set = set(pop.cash_sink_idx.values())

        # ~3% of pre-opened normal personal/shopkeeper accounts stay silent for 20+ days
        # before becoming active, so long dormancy alone does not mark mules (#153).
        silent_until_us: dict[int, int] = {}
        if cfg.days >= 25:
            silent_cands = [
                i
                for i in range(n_reg)
                if ledger.roles[i] == "normal"
                and pop.opened_at_us[i] < start_us
                and str(pop.personas[i]) in ("student", "shopkeeper", "salaried", "elderly")
            ]
            n_silent = min(len(silent_cands), max(1, round(0.03 * len(silent_cands))))
            if n_silent > 0:
                hi_day = min(cfg.days - 2, 37)
                for idx in rng.choice(silent_cands, size=n_silent, replace=False):
                    wake_day = int(rng.integers(21, max(22, hi_day + 1)))
                    silent_until_us[int(idx)] = start_us + (wake_day - 1) * DAY_US

        # ~6% of innocent students have a busy 7-day spending week (fest, travel, exam fees),
        # funded by a parent transfer at the start of the week so they match student mules (#153).
        student_busy_events: dict[tuple[int, int], list[tuple[int, int, str]]] = {}
        innocent_students = [
            int(i)
            for i in pop.student_idx
            if ledger.roles[int(i)] == "normal" and int(i) not in silent_until_us
        ]
        n_busy = min(len(innocent_students), max(1, round(0.06 * len(innocent_students))))
        if n_busy > 0 and cfg.days >= 7:
            for stu in rng.choice(innocent_students, size=n_busy, replace=False):
                stu_i = int(stu)
                b_start = int(rng.integers(2, max(3, cfg.days - 5)))
                parent = pop.family_parent.get(stu_i)
                if parent is not None:
                    top_ts = (
                        start_us
                        + (b_start - 1) * DAY_US
                        + 9 * HOUR_US
                        + int(rng.integers(60, 3540)) * 1_000_000
                    )
                    if top_ts < end_us:
                        student_busy_events.setdefault((b_start, 9), []).append(
                            (top_ts, stu_i, "topup")
                        )
                for d in range(b_start, min(cfg.days + 1, b_start + 7)):
                    day_base = start_us + (d - 1) * DAY_US
                    for hour in (11, 14, 17, 20):
                        ts_us = day_base + hour * HOUR_US + int(rng.integers(60, 3540)) * 1_000_000
                        if ts_us < end_us:
                            student_busy_events.setdefault((d, hour), []).append(
                                (ts_us, stu_i, "spend")
                            )
        for bucket in student_busy_events.values():
            bucket.sort(key=lambda item: item[0])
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
            rec_dormant = dormant_recruited.get(acc)
            if rec_dormant is not None:
                if ts_us < rec_dormant or dormant_post_keep <= 0.0:
                    return False
                if dormant_post_keep < 1.0 and float(rng.random()) >= dormant_post_keep:
                    return False
            wake_us = silent_until_us.get(acc)
            if wake_us is not None and ts_us < wake_us:
                return False
            rec_stu = student_recruited.get(acc)
            if rec_stu is not None and ts_us >= rec_stu:
                if student_post_keep < 1.0 and float(rng.random()) >= student_post_keep:
                    return False
            rec_us = sold_recruited.get(acc)
            if rec_us is not None and ts_us >= rec_us:
                if high_cam:
                    keep_prob = sold_post_floor
                else:
                    days_since = (ts_us - rec_us) / DAY_US
                    keep_prob = sold_post_floor + (1.0 - sold_post_floor) * (0.5**days_since)
                if keep_prob < 1.0 and float(rng.random()) >= keep_prob:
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
            min_excess = 50_000 if str(pop.personas[acc]) == "student" else int(min_amt[acc])
            if excess < min_excess:
                return
            persona_cap = PERSONA_SPEND_PAISE[str(pop.personas[acc])][1]
            if str(pop.personas[acc]) == "student" and excess >= 300_000:
                persona_cap = 200_000
            persona_hi = min(persona_cap, 500_000)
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
            if not high_cam:
                if src in dormant_recruited or dst in dormant_recruited:
                    return False
                if src in sold_recruited and ev_ts >= sold_recruited[src]:
                    return False
                if dst in sold_recruited and ev_ts >= sold_recruited[dst]:
                    return False
            else:
                if (src in dormant_recruited and ev_ts < dormant_recruited[src]) or (
                    dst in dormant_recruited and ev_ts < dormant_recruited[dst]
                ):
                    return False
            if (src in silent_until_us and ev_ts < silent_until_us[src]) or (
                dst in silent_until_us and ev_ts < silent_until_us[dst]
            ):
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
                busy_events = student_busy_events.pop((day, hour), [])
                gang_events = planner.pop_hour_events(day, hour)
                look_events: list[LookalikeEvent] = lookalikes.pop_hour_events(day, hour)
                h_idx = 0
                d_idx = 0
                b_idx = 0
                g_idx = 0
                l_idx = 0

                def flush_scheduled_before(
                    cutoff_us: int,
                    cur_day: int = day,
                    cur_hour: int = hour,
                    cur_habits: list[tuple[int, int, int, int, str]] = habit_events,
                    cur_spends: list[tuple[int, int, int]] = spend_events,
                    cur_busy: list[tuple[int, int, str]] = busy_events,
                    cur_looks: list[LookalikeEvent] = look_events,
                ) -> None:
                    nonlocal h_idx, d_idx, b_idx, g_idx, l_idx, gang_events
                    cur_len = len(cur_habits)
                    spend_len = len(cur_spends)
                    busy_len = len(cur_busy)
                    look_len = len(cur_looks)
                    while True:
                        h_ts = cur_habits[h_idx][0] if h_idx < cur_len else None
                        d_ts = cur_spends[d_idx][0] if d_idx < spend_len else None
                        b_ts = cur_busy[b_idx][0] if b_idx < busy_len else None
                        g_ts = gang_events[g_idx].ts_us if g_idx < len(gang_events) else None
                        l_ts = cur_looks[l_idx].ts_us if l_idx < look_len else None
                        candidates = [
                            t
                            for t in (h_ts, d_ts, b_ts, g_ts, l_ts)
                            if t is not None and t <= cutoff_us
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
                        elif b_ts is not None and b_ts == nxt:
                            b_ts_ev, stu, kind = cur_busy[b_idx]
                            if kind == "topup":
                                parent = pop.family_parent.get(stu)
                                if parent is not None:
                                    t_amt = int(rng.integers(50, 121)) * 10_000
                                    exec_payment(b_ts_ev, parent, stu, t_amt, "P2P")
                            else:
                                b_amt = int(rng.integers(250, 601)) * 100
                                if float(rng.random()) < 0.6:
                                    b_dst = int(
                                        pop.p2m_contacts[stu, int(rng.integers(0, n_p2m_cols))]
                                    )
                                    exec_payment(b_ts_ev, stu, b_dst, b_amt, "P2M")
                                else:
                                    b_dst = int(
                                        pop.p2p_contacts[stu, int(rng.integers(0, n_p2p_cols))]
                                    )
                                    exec_payment(b_ts_ev, stu, b_dst, b_amt, "P2P")
                            b_idx += 1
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
                        # Occasional >₹8,000 cash withdrawals by innocent adults (rent,
                        # wedding, medical bills) so large ATMs are not unique to mules (#153).
                        if (
                            src not in mule_set
                            and str(pop.personas[src]) in ("salaried", "shopkeeper", "elderly")
                            and float(rng.random()) < 0.035
                        ):
                            large_atm = int(rng.integers(17, 51)) * 50_000
                            if int(balances[src]) - ledger.tainted_total(src) >= large_atm:
                                amt = large_atm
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
