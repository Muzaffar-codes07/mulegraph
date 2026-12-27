"""Innocent look-alike behavior patterns (#110 / 04 TRD).

Creates accounts that legitimately exhibit mule-like traffic (rapid pass-through,
fan-in collections, bill-splits, salary-day bursts, and round amounts) while
holding zero stolen money.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from mulegraph.sim.ledger import TaintLedger
from mulegraph.sim.personas import DAY_US, HOUR_US, Population

MIN_EVENT_GAP_US = 60 * 1_000_000
ROUND_COLLECT_PAISE = (50_000, 100_000, 200_000)  # ₹500, ₹1,000, ₹2,000
ROUND_FAMILY_PAISE = (100_000, 200_000, 300_000, 500_000)  # ₹1,000–₹5,000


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
        target = max(n_mules, round(0.025 * n_reg))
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

        q, rem = divmod(target, 4)
        shopkeepers = pick_from(("shopkeeper",), q + (1 if rem > 0 else 0))
        collectors = pick_from(("salaried", "elderly", "student"), q + (1 if rem > 1 else 0))
        splitters = pick_from(("student", "salaried"), q + (1 if rem > 2 else 0))
        salary_bursts = pick_from(("salaried",), target - len(chosen))

        accounts_by_type = {
            "shopkeeper_pass_through": shopkeepers,
            "festival_collection": collectors,
            "bill_split": splitters,
            "salary_burst": salary_bursts,
        }
        for grp in accounts_by_type.values():
            for idx in grp:
                ledger.roles[idx] = "lookalike"

        end_us = start_us + days * DAY_US
        events: dict[tuple[int, int], list[LookalikeEvent]] = {}
        peers = np.array([int(i) for i in pre_normal], dtype=np.int64)
        merchants = pop.merchant_idx[pop.opened_at_us[pop.merchant_idx] < start_us]
        if len(merchants) == 0:
            merchants = peers

        def add_ev(ts_us: int, src: int, dst: int, amt: int, ch: str) -> None:
            if src == dst or ts_us < start_us or ts_us >= end_us:
                return
            offset = ts_us - start_us
            key = (int(offset // DAY_US) + 1, int((offset % DAY_US) // HOUR_US))
            bucket = events.setdefault(key, [])
            bucket.append(LookalikeEvent(ts_us, src, dst, amt, ch))
            bucket.sort(key=lambda e: e.ts_us)

        def pick_senders(hub: int, k: int) -> list[int]:
            pool = peers[peers != hub]
            if len(pool) == 0:
                return []
            return [int(x) for x in rng.choice(pool, size=min(k, len(pool)), replace=False)]

        # 1. Shopkeepers receiving afternoon inflows and forwarding takings within 1-3h.
        for shop in shopkeepers:
            supplier = int(rng.choice(merchants))
            if supplier == shop and len(peers) > 1:
                supplier = int(peers[peers != shop][0])
            step = max(2, days // 6)
            for day in range(int(rng.integers(2, 2 + step)), days + 1, step):
                base = start_us + (day - 1) * DAY_US + 16 * HOUR_US
                total_in = 0
                for s in pick_senders(shop, int(rng.integers(5, 9))):
                    amt = int(rng.integers(5, 25)) * 10_000  # ₹500-₹2,400
                    ts = base + int(rng.integers(1, 100)) * MIN_EVENT_GAP_US
                    add_ev(ts, s, shop, amt, "P2M")
                    total_in += amt
                if total_in >= 10_000:
                    fwd_amt = (total_in * int(rng.integers(80, 96)) // 100 // 100) * 100
                    fwd_ts = (
                        base + 120 * MIN_EVENT_GAP_US + int(rng.integers(10, 90)) * MIN_EVENT_GAP_US
                    )
                    add_ev(fwd_ts, shop, supplier, fwd_amt, "P2P")

        # 2. Festival / society collections: 6-10 small round inflows -> one lump payout.
        for col in collectors:
            payee = int(rng.choice(merchants))
            col_days = sorted({int(d) for d in rng.integers(1, days + 1, size=3)})
            for day in col_days:
                base = start_us + (day - 1) * DAY_US + 11 * HOUR_US
                total_in = 0
                for s in pick_senders(col, int(rng.integers(6, 11))):
                    amt = int(rng.choice(ROUND_COLLECT_PAISE))
                    ts = base + int(rng.integers(1, 150)) * MIN_EVENT_GAP_US
                    add_ev(ts, s, col, amt, "P2P")
                    total_in += amt
                if total_in >= 10_000:
                    out_ts = (
                        base + 180 * MIN_EVENT_GAP_US + int(rng.integers(15, 75)) * MIN_EVENT_GAP_US
                    )
                    add_ev(out_ts, col, payee, total_in, "P2M")

        # 3. Group bill-splits: 4-6 friends send round shares -> organizer settles bill within 1h.
        for org in splitters:
            merchant = int(rng.choice(merchants))
            step = max(3, days // 4)
            for day in range(int(rng.integers(2, 2 + step)), days + 1, step):
                base = start_us + (day - 1) * DAY_US + 19 * HOUR_US
                total_in = 0
                for s in pick_senders(org, int(rng.integers(4, 7))):
                    amt = int(rng.choice(ROUND_COLLECT_PAISE))
                    ts = base + int(rng.integers(1, 45)) * MIN_EVENT_GAP_US
                    add_ev(ts, s, org, amt, "P2P")
                    total_in += amt
                if total_in >= 10_000:
                    out_ts = (
                        base + 55 * MIN_EVENT_GAP_US + int(rng.integers(5, 35)) * MIN_EVENT_GAP_US
                    )
                    add_ev(out_ts, org, merchant, total_in, "P2M")

        # 4. Salary-day bursts to family (13:00-16:00 on days 1 and 31, right after salary).
        for sal in salary_bursts:
            family = [int(x) for x in pop.p2p_contacts[sal] if int(x) != sal][:5]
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

        return cls(accounts_by_type=accounts_by_type, events=events)
