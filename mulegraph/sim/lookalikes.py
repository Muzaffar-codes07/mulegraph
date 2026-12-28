"""Innocent look-alike behavior patterns (#110 / #153 / 04 TRD).

Creates legitimate high-volume accounts (busy shopkeeper takings, festival/society
collections, group bill-splits, salary-day bursts, wedding/house milestones, labour
contractors, and college-fee/vehicle-loan pass-throughs) whose weekly amounts,
few-to-many pass-through shapes, uneven splits, and cash-outs overlap with mule rings
while holding zero stolen money.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from mulegraph.sim.ledger import TaintLedger
from mulegraph.sim.personas import DAY_US, HOUR_US, Population

MIN_EVENT_GAP_US = 60 * 1_000_000
# Housing society / Ganesh-Diwali festival contributions: ₹1,500–₹5,000 per household.
ROUND_COLLECT_PAISE = (150_000, 200_000, 300_000, 500_000)
# Group dinner/travel splits: ₹1,000–₹4,000 per friend.
ROUND_SPLIT_PAISE = (100_000, 150_000, 250_000, 400_000)
# Salaried family support / rent share on payday: ₹5,000–₹20,000 per relative.
ROUND_FAMILY_PAISE = (500_000, 1_000_000, 1_500_000, 2_000_000)
# Wedding / home renovation / hospital contributions pooled by relatives: ₹10,000–₹30,000.
ROUND_MILESTONE_PAISE = (1_000_000, 1_500_000, 2_000_000, 3_000_000)


@dataclass(frozen=True)
class LookalikeEvent:
    """One scheduled clean transfer (ts_us, src, dst, amount_paise, channel)."""

    ts_us: int
    src: int
    dst: int
    amount_paise: int
    channel: str


class LookalikePlanner:
    """Marks innocent look-alike accounts and schedules their burst patterns."""

    def __init__(
        self,
        accounts_by_type: dict[str, list[int]],
        events: dict[tuple[int, int], list[LookalikeEvent]],
    ) -> None:
        self.accounts_by_type = accounts_by_type
        self.all_accounts = [idx for grp in accounts_by_type.values() for idx in grp]
        self._events = events

    @property
    def n_lookalikes(self) -> int:
        return len(self.all_accounts)

    def pop_hour_events(self, day: int, hour: int) -> list[LookalikeEvent]:
        return self._events.pop((day, hour), [])

    @classmethod
    def create(
        cls,
        pop: Population,
        ledger: TaintLedger,
        n_mules: int,
        days: int,
        start_us: int,
        rng: np.random.Generator,
    ) -> LookalikePlanner:
        n_reg = pop.n_regular
        pre_normal = np.array(
            [
                i
                for i in range(n_reg)
                if pop.opened_at_us[i] < start_us and ledger.roles[i] == "normal"
            ],
            dtype=np.int64,
        )
        # Keep ~4.5% of regular accounts (and >= n_mules) as high-volume look-alikes so
        # weekly >₹50,000 and rapid uneven pass-throughs are not unique to mules (#153).
        target = max(n_mules, round(0.045 * n_reg))
        target = min(target, len(pre_normal))

        chosen: set[int] = set()

        def pick_from(mask_personas: tuple[str, ...], count: int) -> list[int]:
            if count <= 0:
                return []
            cands = np.array(
                [
                    int(i)
                    for i in pre_normal
                    if int(i) not in chosen and str(pop.personas[int(i)]) in mask_personas
                ],
                dtype=np.int64,
            )
            if len(cands) == 0:
                cands = np.array(
                    [int(i) for i in pre_normal if int(i) not in chosen], dtype=np.int64
                )
            take = min(count, len(cands))
            if take == 0:
                return []
            picked = [int(x) for x in rng.choice(cands, size=take, replace=False)]
            chosen.update(picked)
            return picked

        # Allocate ~0.8% (~160 at 20k) to labour contractors and ~0.5% to fee/loan pass-throughs,
        # splitting the remainder across the other five patterns.
        n_contractors = min(
            len(pre_normal) // 4, max(1 if len(pre_normal) >= 7 else 0, round(0.008 * n_reg))
        )
        n_passthru = min(
            max(0, len(pre_normal) - n_contractors),
            max(1 if len(pre_normal) >= 12 else 0, round(0.005 * n_reg)),
        )
        contractors = pick_from(("shopkeeper", "salaried"), n_contractors)
        pass_throughs = pick_from(("student", "salaried"), n_passthru)

        rem_target = max(0, target - len(chosen))
        q, rem = divmod(rem_target, 5)
        shopkeepers = pick_from(("shopkeeper",), q + (1 if rem > 0 else 0))
        collectors = pick_from(("salaried", "elderly", "student"), q + (1 if rem > 1 else 0))
        splitters = pick_from(("student", "salaried"), q + (1 if rem > 2 else 0))
        salary_bursts = pick_from(("salaried",), q + (1 if rem > 3 else 0))
        milestones = pick_from(("salaried", "elderly"), max(0, rem_target - (q * 4 + min(rem, 4))))

        accounts_by_type = {
            "shopkeeper_pass_through": shopkeepers,
            "festival_collection": collectors,
            "bill_split": splitters,
            "salary_burst": salary_bursts,
            "family_milestone": milestones,
            "labour_contractor": contractors,
            "fee_loan_pass_through": pass_throughs,
        }
        for grp in accounts_by_type.values():
            for idx in grp:
                ledger.roles[idx] = "lookalike"

        end_us = start_us + days * DAY_US
        events: dict[tuple[int, int], list[LookalikeEvent]] = {}
        peers = np.array([int(i) for i in pre_normal if int(i) not in chosen], dtype=np.int64)
        if len(peers) == 0:
            peers = np.array([int(i) for i in pre_normal], dtype=np.int64)
        merchants = pop.merchant_idx[pop.opened_at_us[pop.merchant_idx] < start_us]
        if len(merchants) == 0:
            merchants = peers
        wealthy_peers = np.array(
            [
                int(i)
                for i in peers
                if str(pop.personas[int(i)]) in ("salaried", "elderly", "shopkeeper")
                and pop.initial_balances[int(i)] >= 1_500_000
            ],
            dtype=np.int64,
        )
        if len(wealthy_peers) == 0:
            wealthy_peers = peers

        def add_ev(ts_us: int, src: int, dst: int, amt: int, ch: str) -> None:
            if src == dst or ts_us < start_us or ts_us >= end_us:
                return
            offset = ts_us - start_us
            key = (int(offset // DAY_US) + 1, int((offset % DAY_US) // HOUR_US))
            bucket = events.setdefault(key, [])
            bucket.append(LookalikeEvent(ts_us, src, dst, amt, ch))
            bucket.sort(key=lambda e: e.ts_us)

        local_circles: dict[int, np.ndarray] = {}

        def pick_senders(hub: int, k: int, pool_arr: np.ndarray | None = None) -> list[int]:
            base_pool = peers if pool_arr is None else pool_arr
            if pool_arr is None:
                circle = local_circles.get(hub)
                if circle is None:
                    cands = base_pool[base_pool != hub]
                    n_circle = min(22, len(cands))
                    circle = (
                        rng.choice(cands, size=n_circle, replace=False)
                        if n_circle > 0
                        else np.array([], dtype=np.int64)
                    )
                    local_circles[hub] = circle
                pool = circle
            else:
                pool = base_pool[base_pool != hub]
            if len(pool) == 0:
                pool = peers[peers != hub]
            if len(pool) == 0:
                return []
            return [int(x) for x in rng.choice(pool, size=min(k, len(pool)), replace=False)]

        # 1. Busy shopkeeper takings: 10-16 customer P2M receipts of ₹2,000-₹5,000
        #    (₹35,000-₹75,000/day, twice a week -> ₹70k-₹1.4L/week) forwarded to supplier.
        for shop in shopkeepers:
            supplier = int(rng.choice(merchants))
            if supplier == shop and len(peers) > 1:
                supplier = int(peers[peers != shop][0])
            step = max(2, days // 12)
            for day in range(int(rng.integers(min(2, days), min(2, days) + step)), days + 1, step):
                base = start_us + (day - 1) * DAY_US + 16 * HOUR_US
                total_in = 0
                for s in pick_senders(shop, int(rng.integers(10, 17))):
                    amt = int(rng.integers(20, 51)) * 10_000
                    ts = base + int(rng.integers(1, 100)) * MIN_EVENT_GAP_US
                    add_ev(ts, s, shop, amt, "P2M")
                    total_in += amt
                if total_in >= 10_000:
                    fwd_amt = (total_in * int(rng.integers(82, 96)) // 100 // 100) * 100
                    fwd_ts = (
                        base + 120 * MIN_EVENT_GAP_US + int(rng.integers(10, 90)) * MIN_EVENT_GAP_US
                    )
                    add_ev(fwd_ts, shop, supplier, fwd_amt, "P2P")

        # 2. Festival / housing-society collections: 12-20 round ₹1,500-₹5,000 inflows
        #    (₹35,000-₹85,000/event) -> vendor settlement on P2M.
        for col in collectors:
            payee = int(rng.choice(merchants))
            n_events = 2 if days <= 15 else 4
            col_days = sorted({int(d) for d in rng.integers(min(2, days), days + 1, size=n_events)})
            for day in col_days:
                base = start_us + (day - 1) * DAY_US + 11 * HOUR_US
                total_in = 0
                for s in pick_senders(col, int(rng.integers(12, 21))):
                    amt = int(rng.choice(ROUND_COLLECT_PAISE))
                    ts = base + int(rng.integers(1, 150)) * MIN_EVENT_GAP_US
                    add_ev(ts, s, col, amt, "P2P")
                    total_in += amt
                if total_in >= 10_000:
                    out_ts = (
                        base + 180 * MIN_EVENT_GAP_US + int(rng.integers(15, 75)) * MIN_EVENT_GAP_US
                    )
                    add_ev(out_ts, col, payee, total_in, "P2M")

        # 3. Group bill-splits (travel/events): 6-11 friends send ₹1,000-₹4,000 -> P2M bill.
        for org in splitters:
            merchant = int(rng.choice(merchants))
            step = max(2, days // 8)
            for day in range(int(rng.integers(min(2, days), min(2, days) + step)), days + 1, step):
                base = start_us + (day - 1) * DAY_US + 19 * HOUR_US
                total_in = 0
                for s in pick_senders(org, int(rng.integers(6, 12))):
                    amt = int(rng.choice(ROUND_SPLIT_PAISE))
                    ts = base + int(rng.integers(1, 45)) * MIN_EVENT_GAP_US
                    add_ev(ts, s, org, amt, "P2P")
                    total_in += amt
                if total_in >= 10_000:
                    out_ts = (
                        base + 55 * MIN_EVENT_GAP_US + int(rng.integers(5, 35)) * MIN_EVENT_GAP_US
                    )
                    add_ev(out_ts, org, merchant, total_in, "P2M")

        # 4. Salary-day bursts to family & rent (13:00-16:00 on days 1 and 31, ₹5,000-₹20,000).
        for sal in salary_bursts:
            family = [
                int(x)
                for x in pop.p2p_contacts[sal]
                if int(x) != sal and ledger.roles[int(x)] == "normal"
            ][:5]
            if len(family) < 4:
                family = pick_senders(sal, 5)
            for day in (1, 31):
                if day > days:
                    continue
                base = start_us + (day - 1) * DAY_US + 13 * HOUR_US
                for j, dst in enumerate(family):
                    amt = int(rng.choice(ROUND_FAMILY_PAISE))
                    ts = base + (j * 25 + int(rng.integers(1, 20))) * MIN_EVENT_GAP_US
                    add_ev(ts, sal, dst, amt, "P2P")

        # 5. Wedding / house / medical milestone: relatives pool ₹10,000-₹30,000 (₹50k-₹1.2L),
        #    and organizer pays 2-4 merchants (jeweller, builder, hospital) over 2-6 hours.
        for hub in milestones:
            n_milestones = 1 if days <= 15 else 2
            m_days = sorted(
                {int(d) for d in rng.integers(min(3, days), max(4, days + 1), size=n_milestones)}
            )
            for day in m_days:
                if day > days:
                    continue
                base = start_us + (day - 1) * DAY_US + 10 * HOUR_US
                total_in = 0
                for s in pick_senders(hub, int(rng.integers(4, 7)), pool_arr=wealthy_peers):
                    amt = int(rng.choice(ROUND_MILESTONE_PAISE))
                    ts = base + int(rng.integers(1, 160)) * MIN_EVENT_GAP_US
                    add_ev(ts, s, hub, amt, "P2P")
                    total_in += amt
                if total_in >= 200_000:
                    n_vendors = int(rng.integers(2, 5))
                    vendors = [int(v) for v in rng.choice(merchants, size=n_vendors, replace=True)]
                    rem_amt = (total_in * int(rng.integers(85, 98)) // 100 // 100) * 100
                    weights = rng.dirichlet(np.ones(n_vendors))
                    for k_idx, vendor in enumerate(vendors):
                        share = (
                            rem_amt
                            if k_idx == n_vendors - 1
                            else max(100_000, int(rem_amt * float(weights[k_idx])) // 100 * 100)
                        )
                        share = min(share, rem_amt)
                        if share < 10_000:
                            continue
                        rem_amt -= share
                        out_ts = (
                            base + (200 + k_idx * 45 + int(rng.integers(5, 35))) * MIN_EVENT_GAP_US
                        )
                        add_ev(out_ts, hub, vendor, share, "P2M")

        # 6. Labour contractors: 1-3 builder payouts of ₹30,000-₹1,30,000 total every 5-9 days,
        #    split within hours into uneven wages to 3-9 workers who withdraw or remit home (#153).
        worker_pool = np.array(
            [int(i) for i in peers if str(pop.personas[int(i)]) != "merchant"],
            dtype=np.int64,
        )
        if len(worker_pool) == 0:
            worker_pool = peers
        for con in contractors:
            builders = [
                int(b) for b in rng.choice(merchants, size=min(3, len(merchants)), replace=True)
            ]
            crew = pick_senders(con, int(rng.integers(6, 11)), pool_arr=worker_pool)
            if not builders or len(crew) < 2:
                continue
            step = int(rng.integers(5, 10))
            first_day = int(rng.integers(min(2, days), min(days, 7) + 1))
            for day in range(first_day, days + 1, step):
                base = start_us + (day - 1) * DAY_US + int(rng.integers(9, 13)) * HOUR_US
                n_in = int(rng.integers(1, 4))
                total_budget = int(rng.integers(3_000_000, 13_000_001)) // 100 * 100
                in_weights = rng.dirichlet(np.ones(n_in))
                total_in = 0
                last_in_ts = base
                for i_idx in range(n_in):
                    part_in = (
                        total_budget - total_in
                        if i_idx == n_in - 1
                        else max(300_000, int(total_budget * float(in_weights[i_idx])) // 100 * 100)
                    )
                    part_in = min(part_in, total_budget - total_in)
                    if part_in < 100_000:
                        continue
                    in_ts = base + (i_idx * 25 + int(rng.integers(1, 20))) * MIN_EVENT_GAP_US
                    add_ev(in_ts, builders[i_idx % len(builders)], con, part_in, "P2P")
                    total_in += part_in
                    last_in_ts = max(last_in_ts, in_ts)

                if total_in < 500_000:
                    continue
                n_workers = min(len(crew), int(rng.integers(3, 10)))
                paid_crew = [int(w) for w in rng.choice(crew, size=n_workers, replace=False)]
                wage_pool = (total_in * int(rng.integers(84, 97)) // 100 // 100) * 100
                w_weights = rng.dirichlet(np.ones(n_workers))
                rem_wage = wage_pool
                for w_idx, worker in enumerate(paid_crew):
                    wage = (
                        rem_wage
                        if w_idx == n_workers - 1
                        else max(150_000, int(wage_pool * float(w_weights[w_idx])) // 100 * 100)
                    )
                    wage = min(wage, rem_wage)
                    if wage < 100_000:
                        continue
                    rem_wage -= wage
                    w_ts = last_in_ts + int(rng.integers(25, 240)) * MIN_EVENT_GAP_US
                    add_ev(w_ts, con, worker, wage, "P2P")
                    # Workers withdraw cash at an ATM or remit home within hours.
                    w_out = (wage * int(rng.integers(60, 92)) // 100 // 100) * 100
                    if w_out >= 100_000:
                        out_ts = w_ts + int(rng.integers(30, 240)) * MIN_EVENT_GAP_US
                        if float(rng.random()) < 0.65:
                            sink = pop.cash_sink_idx[str(pop.bank_ids[worker])]
                            add_ev(out_ts, worker, sink, min(w_out, 2_500_000), "ATM_CASHOUT")
                        else:
                            home = int(
                                pop.p2p_contacts[
                                    worker, int(rng.integers(0, pop.p2p_contacts.shape[1]))
                                ]
                            )
                            add_ev(out_ts, worker, home, w_out, "P2P")

        # 7. College fees / car-loan pass-throughs: 1-2 senders (parents or lender) ->
        #    ₹40,000-₹1,20,000 paid out the same day in 2-4 uneven parts to merchants (#153).
        for hub in pass_throughs:
            n_ev = 1 if days <= 15 else 2
            p_days = sorted({int(d) for d in rng.integers(min(2, days), days + 1, size=n_ev)})
            for day in p_days:
                base = start_us + (day - 1) * DAY_US + int(rng.integers(9, 14)) * HOUR_US
                n_send = int(rng.integers(1, 3))
                senders = [int(x) for x in rng.choice(merchants, size=n_send, replace=True)]
                total_budget = int(rng.integers(4_000_000, 12_000_001)) // 100 * 100
                s_weights = rng.dirichlet(np.ones(n_send))
                total_in = 0
                last_ts = base
                for s_idx, sender in enumerate(senders):
                    part_in = (
                        total_budget - total_in
                        if s_idx == n_send - 1
                        else max(500_000, int(total_budget * float(s_weights[s_idx])) // 100 * 100)
                    )
                    part_in = min(part_in, total_budget - total_in)
                    if part_in < 100_000:
                        continue
                    in_ts = base + (s_idx * 30 + int(rng.integers(1, 25))) * MIN_EVENT_GAP_US
                    add_ev(in_ts, sender, hub, part_in, "P2P")
                    total_in += part_in
                    last_ts = max(last_ts, in_ts)
                if total_in < 500_000:
                    continue
                n_parts = int(rng.integers(2, 5))
                payees = [int(v) for v in rng.choice(merchants, size=n_parts, replace=True)]
                out_total = (total_in * int(rng.integers(85, 98)) // 100 // 100) * 100
                o_weights = rng.dirichlet(np.ones(n_parts))
                rem_out = out_total
                for o_idx, payee in enumerate(payees):
                    amt = (
                        rem_out
                        if o_idx == n_parts - 1
                        else max(200_000, int(out_total * float(o_weights[o_idx])) // 100 * 100)
                    )
                    amt = min(amt, rem_out)
                    if amt < 100_000:
                        continue
                    rem_out -= amt
                    out_ts = last_ts + int(rng.integers(30, 300)) * MIN_EVENT_GAP_US
                    add_ev(out_ts, hub, payee, amt, "P2M")

        return cls(accounts_by_type=accounts_by_type, events=events)
