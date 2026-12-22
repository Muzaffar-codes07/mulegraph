"""Core agent-based UPI payment simulator engine (Saharsha)."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from mulegraph import io
from mulegraph.sim.complaints import generate_complaints
from mulegraph.sim.config import SimConfig
from mulegraph.sim.gangs import PlannedGangTransfer, plan_rings
from mulegraph.sim.ledger import TaintLedger
from mulegraph.sim.lookalikes import LookalikePlan, select_lookalikes
from mulegraph.sim.personas import DAY_US, HOUR_US, HOUR_WEIGHTS, Population, build_population
from mulegraph.truth import Truth, write_truth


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


@dataclass
class SimOutput:
    """In-memory simulation outputs ready to validate and write to Parquet."""

    accounts: pd.DataFrame
    payments: pd.DataFrame
    complaints: pd.DataFrame
    acc_truth: pd.DataFrame
    pay_truth: pd.DataFrame
    ledger_df: pd.DataFrame
    meta: io.Meta

    def write(self, out_dir: Path) -> Path:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        io.write_table(self.accounts, out_dir, io.ACCOUNTS)
        io.write_table(self.payments, out_dir, io.PAYMENTS)
        io.write_table(self.complaints, out_dir, io.COMPLAINTS)
        self.meta.write(out_dir)
        write_truth(
            Truth(
                accounts=self.acc_truth,
                payments=self.pay_truth,
                ledger=self.ledger_df,
            ),
            out_dir,
        )
        return out_dir


class World:
    """Deterministic UPI-style payment simulator with exact taint conservation."""

    def __init__(self, cfg: SimConfig) -> None:
        self.cfg = cfg
        self.rng = np.random.default_rng(cfg.seed)
        self.start_ts = pd.Timestamp(cfg.start)
        self.start_us = int(self.start_ts.value // 1_000)
        self.end_ts = self.start_ts + pd.Timedelta(days=cfg.days)

    def run(self) -> SimOutput:
        cfg = self.cfg
        rng = self.rng
        pop = build_population(cfg.n_accounts, cfg.n_banks, self.start_us, rng)
        ring_plan = plan_rings(pop, cfg, self.start_us, rng)

        # Look-alikes must be at least as numerous as mules (FR-SIM-04)
        min_lookalikes = max(
            len(ring_plan.mule_set), 4 if cfg.toy else int(len(ring_plan.mule_set) * 1.15)
        )
        la_plan = select_lookalikes(pop, min_lookalikes, ring_plan.all_involved, rng)

        balances = pop.initial_balances.copy()
        tainted_total = np.zeros(len(pop.account_ids), dtype=np.int64)
        ledger = TaintLedger(pop.account_ids)

        # Pre-index gang transfers by hour bucket for O(1) lookup inside loop
        gang_by_hour: dict[int, list[PlannedGangTransfer]] = {}
        for tr in ring_plan.scheduled_transfers:
            h_idx = int((tr.ts_us - self.start_us) // HOUR_US)
            h_idx = max(0, min(cfg.days * 24 - 1, h_idx))
            gang_by_hour.setdefault(h_idx, []).append(tr)

        # Payment buffers (flat lists -> single DataFrame conversion at end)
        p_txn: list[int] = []
        p_ts: list[int] = []
        p_src: list[int] = []
        p_dst: list[int] = []
        p_amt: list[int] = []
        p_ch: list[str] = []
        p_case: list[str | None] = []

        first_scam_in: dict[int, int] = {}
        victim_scam_txns: list[tuple[int, int, str, int]] = []
        txn_id = 1

        # Precompute account arrays for fast vectorized normal sampling
        n_reg = pop.n_regular
        reg_indices = np.arange(n_reg, dtype=np.int64)
        mule_mask = np.zeros(len(pop.account_ids), dtype=bool)
        for m_idx in ring_plan.mule_set:
            mule_mask[m_idx] = True
        dormant_mask = np.zeros(len(pop.account_ids), dtype=bool)
        for d_idx in ring_plan.dormant_mules:
            dormant_mask[d_idx] = True

        # Active share for recruited mules based on difficulty dial camouflage
        camo = cfg.camouflage
        recruited_arr = np.full(len(pop.account_ids), np.iinfo(np.int64).max, dtype=np.int64)
        for m_idx, rec_us in ring_plan.recruited_by_idx.items():
            recruited_arr[m_idx] = rec_us

        merchants = pop.merchant_idx
        shopkeepers = pop.shopkeeper_idx
        non_merchants = np.concatenate(
            [pop.student_idx, pop.salaried_idx, pop.shopkeeper_idx, pop.elderly_idx]
        )
        p2m_targets = (
            np.concatenate([merchants, shopkeepers])
            if len(merchants) and len(shopkeepers)
            else merchants
        )

        # Average normal payments/day across population (targets ~1-1.6M for 20k x 45d)
        daily_base = max(40, int(n_reg * 1.35))

        def record_payment(
            ts_us: int,
            src: int,
            dst: int,
            amt: int,
            channel: str,
            case_id: str | None = None,
        ) -> int:
            nonlocal txn_id
            tid = txn_id
            txn_id += 1
            balances[src] -= amt
            balances[dst] += amt
            p_txn.append(tid)
            p_ts.append(ts_us)
            p_src.append(src)
            p_dst.append(dst)
            p_amt.append(amt)
            p_ch.append(channel)
            p_case.append(case_id)
            return tid

        for day in range(cfg.days):
            day_start_us = self.start_us + day * DAY_US
            festival_pooled: dict[int, int] = {}

            # Hourly loop
            for hour in range(24):
                h_global = day * 24 + hour
                h_start_us = day_start_us + hour * HOUR_US

                # Collect jittered income credits & look-alikes for this hour
                special_events: list[tuple[int, str, int, int, int, str]] = []
                if day in (0, 30) and hour in (9, 10):
                    special_events.extend(
                        self._collect_income_credits_hour(hour, h_start_us, pop, rng)
                    )
                special_events.extend(
                    self._collect_lookalikes_hour(day, hour, h_start_us, pop, la_plan, rng)
                )
                special_events.sort(key=lambda ev: ev[0])

                # Collect events for this hour as tuples: (ts_us, kind, payload)
                # Normal payments: vectorized draw scaled by diurnal curve
                n_norm = int(rng.poisson(daily_base * HOUR_WEIGHTS[hour]))
                norm_srcs = rng.choice(non_merchants, size=n_norm, replace=True)
                norm_mins = rng.integers(0, 60 * 60, size=n_norm, dtype=np.int64) * 1_000_000
                norm_is_p2m = rng.random(n_norm) < 0.42
                norm_dst_p2m = (
                    rng.choice(p2m_targets, size=n_norm, replace=True)
                    if len(p2m_targets)
                    else norm_srcs
                )
                contact_cols = rng.integers(0, pop.p2p_contacts.shape[1], size=n_norm)
                contact_dsts = pop.p2p_contacts[norm_srcs, contact_cols]
                random_dsts = rng.choice(reg_indices, size=n_norm, replace=True)
                use_contact = rng.random(n_norm) < 0.85
                norm_dst_p2p = np.where(use_contact, contact_dsts, random_dsts)
                norm_amts = np.clip(
                    np.round(rng.lognormal(mean=np.log(45_000), sigma=0.95, size=n_norm) / 100.0)
                    * 100,
                    5_000,  # ₹50
                    800_000,  # ₹8,000
                ).astype(np.int64)

                gang_events = gang_by_hour.get(h_global, [])
                events_idx = np.argsort(norm_mins)
                g_pos = 0
                g_len = len(gang_events)
                s_pos = 0
                s_len = len(special_events)

                for ei in events_idx:
                    ev_ts = h_start_us + int(norm_mins[ei])
                    while s_pos < s_len and special_events[s_pos][0] <= ev_ts:
                        while (
                            g_pos < g_len and gang_events[g_pos].ts_us <= special_events[s_pos][0]
                        ):
                            self._exec_gang_transfer(
                                gang_events[g_pos],
                                pop,
                                balances,
                                tainted_total,
                                ledger,
                                first_scam_in,
                                victim_scam_txns,
                                record_payment,
                            )
                            g_pos += 1
                        self._exec_special_event(
                            special_events[s_pos],
                            pop,
                            balances,
                            tainted_total,
                            festival_pooled,
                            record_payment,
                        )
                        s_pos += 1
                    while g_pos < g_len and gang_events[g_pos].ts_us <= ev_ts:
                        self._exec_gang_transfer(
                            gang_events[g_pos],
                            pop,
                            balances,
                            tainted_total,
                            ledger,
                            first_scam_in,
                            victim_scam_txns,
                            record_payment,
                        )
                        g_pos += 1
                    self._exec_normal_payment(
                        ev_ts,
                        int(norm_srcs[ei]),
                        int(norm_dst_p2m[ei] if norm_is_p2m[ei] else norm_dst_p2p[ei]),
                        int(norm_amts[ei]),
                        "P2M" if norm_is_p2m[ei] else "P2P",
                        mule_mask,
                        dormant_mask,
                        recruited_arr,
                        pop.opened_at_us,
                        camo,
                        balances,
                        tainted_total,
                        record_payment,
                        rng,
                    )
                while s_pos < s_len:
                    while g_pos < g_len and gang_events[g_pos].ts_us <= special_events[s_pos][0]:
                        self._exec_gang_transfer(
                            gang_events[g_pos],
                            pop,
                            balances,
                            tainted_total,
                            ledger,
                            first_scam_in,
                            victim_scam_txns,
                            record_payment,
                        )
                        g_pos += 1
                    self._exec_special_event(
                        special_events[s_pos],
                        pop,
                        balances,
                        tainted_total,
                        festival_pooled,
                        record_payment,
                    )
                    s_pos += 1
                while g_pos < g_len:
                    self._exec_gang_transfer(
                        gang_events[g_pos],
                        pop,
                        balances,
                        tainted_total,
                        ledger,
                        first_scam_in,
                        victim_scam_txns,
                        record_payment,
                    )
                    g_pos += 1

        # Build output DataFrames in one shot
        acc_ids = pop.account_ids
        bank_ids = pop.bank_ids

        accounts_df = pd.DataFrame(
            {
                "account_id": acc_ids,
                "bank_id": bank_ids.tolist(),
                "persona": pop.personas.tolist(),
                "opened_at": pd.to_datetime(pop.opened_at_us, unit="us"),
                "initial_balance_paise": pop.initial_balances.astype(np.int64),
            }
        )

        src_arr = np.asarray(p_src, dtype=np.int64)
        dst_arr = np.asarray(p_dst, dtype=np.int64)
        id_arr = np.asarray(acc_ids, dtype=object)

        payments_df = pd.DataFrame(
            {
                "txn_id": np.asarray(p_txn, dtype=np.int64),
                "ts": pd.to_datetime(np.asarray(p_ts, dtype=np.int64), unit="us"),
                "src_account": id_arr[src_arr],
                "dst_account": id_arr[dst_arr],
                "amount_paise": np.asarray(p_amt, dtype=np.int64),
                "channel": p_ch,
                "src_bank": bank_ids[src_arr],
                "dst_bank": bank_ids[dst_arr],
            }
        )
        # Ensure strict chronological ordering while keeping unique txn_id
        payments_df = payments_df.sort_values(["ts", "txn_id"], kind="mergesort").reset_index(
            drop=True
        )

        complaints_df = generate_complaints(
            victim_scam_txns,
            acc_ids,
            rng,
            report_prob=cfg.complaint_prob,
            median_delay_h=cfg.complaint_delay_median_h,
        )

        # Build truth tables
        la_set = set(int(x) for x in la_plan.all_indices.tolist())
        roles: list[str] = []
        ring_ids: list[str | None] = []
        recruited_list: list[pd.Timestamp | pd.NaT.__class__] = []
        first_in_list: list[pd.Timestamp | pd.NaT.__class__] = []

        for i in range(len(acc_ids)):
            if i in ring_plan.role_by_idx:
                roles.append(ring_plan.role_by_idx[i])
                ring_ids.append(ring_plan.ring_by_idx.get(i))
            elif i in la_set:
                roles.append("lookalike")
                ring_ids.append(None)
            else:
                roles.append("normal")
                ring_ids.append(None)

            rec_us = ring_plan.recruited_by_idx.get(i)
            recruited_list.append(pd.Timestamp(rec_us, unit="us") if rec_us is not None else pd.NaT)
            fin_us = first_scam_in.get(i)
            first_in_list.append(pd.Timestamp(fin_us, unit="us") if fin_us is not None else pd.NaT)

        acc_truth = pd.DataFrame(
            {
                "account_id": acc_ids,
                "role": roles,
                "ring_id": ring_ids,
                "recruited_at": recruited_list,
                "first_scam_in_at": first_in_list,
            }
        )

        pay_truth = pd.DataFrame(
            {
                "txn_id": np.asarray(p_txn, dtype=np.int64),
                "scam_case_id": p_case,
            }
        )

        meta = io.Meta(
            level=cfg.level,
            seed=cfg.seed,
            start_ts=self.start_ts.isoformat(),
            end_ts=self.end_ts.isoformat(),
            n_accounts=len(accounts_df),
            n_payments=len(payments_df),
            n_rings=len(ring_plan.rings),
            git_commit=_git_commit(),
        )

        return SimOutput(
            accounts=accounts_df,
            payments=payments_df,
            complaints=complaints_df,
            acc_truth=acc_truth,
            pay_truth=pay_truth,
            ledger_df=ledger.to_dataframe(),
            meta=meta,
        )

    def _exec_normal_payment(
        self,
        ts_us: int,
        src: int,
        dst: int,
        amt: int,
        channel: str,
        mule_mask: np.ndarray,
        dormant_mask: np.ndarray,
        recruited_arr: np.ndarray,
        opened_at_us: np.ndarray,
        camo: float,
        balances: np.ndarray,
        tainted_total: np.ndarray,
        record_payment,
        rng: np.random.Generator,
    ) -> None:
        if src == dst or ts_us < int(opened_at_us[src]):
            return
        if dormant_mask[src] and ts_us < recruited_arr[src]:
            return
        # Camouflage dial: recruited mules keep only `camo` share of normal activity
        if mule_mask[src] and ts_us >= recruited_arr[src] and rng.random() > camo:
            return
        clean_avail = int(balances[src] - tainted_total[src])
        if clean_avail <= 100:
            return
        actual = min(amt, clean_avail)
        if actual > 0:
            record_payment(ts_us, src, dst, actual, channel, None)

    def _exec_gang_transfer(
        self,
        tr: PlannedGangTransfer,
        pop: Population,
        balances: np.ndarray,
        tainted_total: np.ndarray,
        ledger: TaintLedger,
        first_scam_in: dict[int, int],
        victim_scam_txns: list[tuple[int, int, str, int]],
        record_payment,
    ) -> None:
        if tr.is_victim_payment:
            avail = int(balances[tr.src_idx] - tainted_total[tr.src_idx])
            amt = min(tr.amount_paise, avail)
            if amt <= 0:
                return
            tid = record_payment(tr.ts_us, tr.src_idx, tr.dst_idx, amt, tr.channel, tr.scam_case_id)
            ledger.inject(tr.scam_case_id, tr.dst_idx, tid, tr.ts_us, amt)
            tainted_total[tr.dst_idx] += amt
            first_scam_in.setdefault(tr.dst_idx, tr.ts_us)
            victim_scam_txns.append((tid, tr.ts_us, tr.victim_account_id, amt))
        else:
            held = ledger.held(tr.scam_case_id, tr.src_idx)
            amt = min(tr.amount_paise, held, int(balances[tr.src_idx]))
            if amt <= 0:
                return
            tid = record_payment(tr.ts_us, tr.src_idx, tr.dst_idx, amt, tr.channel, tr.scam_case_id)
            moved = ledger.transfer(tr.scam_case_id, tr.src_idx, tr.dst_idx, tid, tr.ts_us, amt)
            tainted_total[tr.src_idx] -= moved
            tainted_total[tr.dst_idx] += moved
            if tr.dst_idx < pop.n_regular and pop.personas[tr.dst_idx] != "merchant":
                first_scam_in.setdefault(tr.dst_idx, tr.ts_us)

    def _collect_income_credits_hour(
        self,
        hour: int,
        h_start_us: int,
        pop: Population,
        rng: np.random.Generator,
    ) -> list[tuple[int, str, int, int, int, str]]:
        # Merchants act as employer/pension payers to keep double-entry balances consistent
        payers = pop.merchant_idx if len(pop.merchant_idx) > 0 else pop.shopkeeper_idx
        if len(payers) == 0:
            return []

        events: list[tuple[int, str, int, int, int, str]] = []
        if hour == 9:
            for sal in pop.salaried_idx:
                payer = int(payers[int(sal) % len(payers)])
                amt = int(rng.integers(25_000, 120_001)) * 100
                ts_us = h_start_us + int(rng.integers(0, HOUR_US))
                events.append((ts_us, "income", payer, int(sal), amt, "SALARY"))
        elif hour == 10:
            for eld in pop.elderly_idx:
                payer = int(payers[int(eld) % len(payers)])
                amt = int(rng.integers(10_000, 40_001)) * 100
                ts_us = h_start_us + int(rng.integers(0, HOUR_US))
                events.append((ts_us, "income", payer, int(eld), amt, "PENSION"))
        return events

    def _collect_lookalikes_hour(
        self,
        day: int,
        hour: int,
        h_start_us: int,
        pop: Population,
        la_plan: LookalikePlan,
        rng: np.random.Generator,
    ) -> list[tuple[int, str, int, int, int, str]]:
        if len(pop.merchant_idx) == 0:
            return []

        events: list[tuple[int, str, int, int, int, str]] = []

        # 1. Salary-day bursts (salaried paying family + rent) at 10:00
        if hour == 10 and day in (1, 31):
            for idx in la_plan.salary_bursters:
                b_idx = int(idx)
                for rec in pop.salaried_family.get(b_idx, []):
                    if rec != b_idx:
                        ts_us = h_start_us + int(rng.integers(0, HOUR_US))
                        events.append((ts_us, "clean", b_idx, rec, 200_000, "P2P"))

        # 2a. Weekly festival / society pool collections at 11:00
        elif hour == 11 and day % 7 == 5:
            for idx in la_plan.festival_collectors:
                c_idx = int(idx)
                senders = rng.choice(
                    pop.salaried_idx, size=min(4, len(pop.salaried_idx)), replace=False
                )
                for snd in senders:
                    snd_i = int(snd)
                    if snd_i != c_idx:
                        ts_us = h_start_us + int(rng.integers(0, HOUR_US))
                        events.append((ts_us, "festival_in", snd_i, c_idx, 100_000, "P2P"))

        # 2b. Weekly festival / society pool payout at 18:00
        elif hour == 18 and day % 7 == 5:
            for idx in la_plan.festival_collectors:
                c_idx = int(idx)
                dst = int(pop.merchant_idx[c_idx % len(pop.merchant_idx)])
                if dst != c_idx:
                    ts_us = h_start_us + int(rng.integers(0, HOUR_US))
                    events.append((ts_us, "festival_out", c_idx, dst, 0, "P2M"))

        # 3. Group bill splitting (students) at 19:00
        elif hour == 19 and day % 4 == 2 and len(pop.student_idx) > 4:
            for idx in la_plan.bill_splitters:
                sp_idx = int(idx)
                friends = rng.choice(
                    pop.student_idx, size=min(3, len(pop.student_idx)), replace=False
                )
                for fr in friends:
                    fr_i = int(fr)
                    if fr_i != sp_idx:
                        amt = int(rng.integers(25_000, 60_000))
                        ts_us = h_start_us + int(rng.integers(0, HOUR_US))
                        events.append((ts_us, "clean", fr_i, sp_idx, amt, "P2P"))

        # 4. Shopkeepers forwarding daily takings to a supplier at 20:00
        elif hour == 20:
            for idx in la_plan.shop_forwarders:
                s_idx = int(idx)
                dst = int(pop.merchant_idx[s_idx % len(pop.merchant_idx)])
                if dst != s_idx:
                    amt = int(rng.integers(150_000, 800_000))
                    ts_us = h_start_us + int(rng.integers(0, HOUR_US))
                    events.append((ts_us, "shop_fwd", s_idx, dst, amt, "P2M"))

        return events

    def _exec_special_event(
        self,
        ev: tuple[int, str, int, int, int, str],
        pop: Population,
        balances: np.ndarray,
        tainted_total: np.ndarray,
        festival_pooled: dict[int, int],
        record_payment,
    ) -> None:
        ts_us, kind, src, dst, amt, channel = ev
        if kind == "income":
            if int(balances[src]) >= amt:
                record_payment(ts_us, src, dst, amt, channel, None)
            return

        clean = int(balances[src] - tainted_total[src])
        if clean <= 0:
            return

        if kind == "clean":
            actual = min(clean, amt)
            if actual > 0:
                record_payment(ts_us, src, dst, actual, channel, None)
        elif kind == "festival_in":
            contrib = min(clean, amt)
            if contrib > 0:
                record_payment(ts_us, src, dst, contrib, channel, None)
                festival_pooled[dst] = festival_pooled.get(dst, 0) + contrib
        elif kind == "festival_out":
            pooled = festival_pooled.pop(src, 0)
            actual = min(pooled, clean)
            if actual > 0:
                record_payment(ts_us, src, dst, actual, channel, None)
        elif kind == "shop_fwd":
            if clean > 200_000:
                actual = min(clean // 4, amt)
                if actual > 0:
                    record_payment(ts_us, src, dst, actual, channel, None)
