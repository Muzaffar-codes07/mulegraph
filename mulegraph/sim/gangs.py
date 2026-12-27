"""Toy gang planner: victim -> L1 mule -> L2 mules -> cash-out (#108)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from mulegraph.eval.split import split_days
from mulegraph.sim.ledger import TaintLedger
from mulegraph.sim.personas import DAY_US, HOUR_US, Population

MIN_RING_MEMBERS = 4  # 1 mule_l1, 2 mule_l2, 1 cashout
TOY_RING_COUNT = 3


@dataclass(frozen=True)
class RingSpec:
    ring_id: str
    mule_l1: int
    mule_l2: tuple[int, int]
    cashout: int


@dataclass(frozen=True)
class PlannedHop:
    ts_us: int
    case_id: str
    src: int
    dst: int
    amount_paise: int
    channel: str
    kind: str  # "theft" or "forward"
    ring_idx: int = -1
    follow_mode: str = "full"


class GangPlanner:
    """Recruits fraud rings and schedules victim -> L1 -> L2 -> cash-out chains."""

    def __init__(
        self,
        rings: list[RingSpec],
        victim_candidates: np.ndarray,
        shop_candidates: np.ndarray,
        pop: Population,
        start_us: int,
        end_us: int,
        rng: np.random.Generator,
    ) -> None:
        self.rings = rings
        self._pending: dict[tuple[int, int], list[PlannedHop]] = {}
        self._victim_candidates = victim_candidates
        self._shop_candidates = shop_candidates
        self._pop = pop
        self._start_us = start_us
        self._end_us = end_us
        self._rng = rng

    @property
    def n_rings(self) -> int:
        return len(self.rings)

    @classmethod
    def create(
        cls,
        pop: Population,
        ledger: TaintLedger,
        days: int,
        start_us: int,
        rng: np.random.Generator,
    ) -> GangPlanner:
        n_reg = pop.n_regular
        pre_opened = pop.opened_at_us[:n_reg] < start_us
        mule_pool = np.flatnonzero(
            pre_opened & np.isin(pop.personas[:n_reg], ["student", "salaried"])
        )
        if len(mule_pool) < TOY_RING_COUNT * MIN_RING_MEMBERS:
            mule_pool = np.flatnonzero(
                pre_opened & np.isin(pop.personas[:n_reg], ["student", "salaried", "elderly"])
            )

        n_rings = min(TOY_RING_COUNT, len(mule_pool) // MIN_RING_MEMBERS)
        picked = rng.choice(mule_pool, size=n_rings * MIN_RING_MEMBERS, replace=False)
        ring_set = {int(x) for x in picked}

        rings: list[RingSpec] = []
        for r_idx in range(n_rings):
            l1, l2_a, l2_b, co = (int(x) for x in picked[r_idx * 4 : r_idx * 4 + 4])
            ring_id = f"R{r_idx + 1:03d}"
            # Recruit Day 1 morning (01:00-08:59) before any campaign fires.
            recruited_us = start_us + int(rng.integers(1, 9)) * HOUR_US
            for acc, role in (
                (l1, "mule_l1"),
                (l2_a, "mule_l2"),
                (l2_b, "mule_l2"),
                (co, "cashout"),
            ):
                ledger.assign_role(acc, role, ring_id, recruited_us)
            rings.append(RingSpec(ring_id, l1, (l2_a, l2_b), co))

        victims = np.array(
            [
                int(i)
                for i in np.flatnonzero(
                    pre_opened & np.isin(pop.personas[:n_reg], ["salaried", "elderly", "student"])
                )
                if int(i) not in ring_set
            ],
            dtype=np.int64,
        )
        shops = np.concatenate([pop.shopkeeper_idx, pop.merchant_idx])
        planner = cls(
            rings,
            victims,
            shops if len(shops) > 0 else victims,
            pop,
            start_us,
            start_us + days * DAY_US,
            rng,
        )
        planner._schedule_campaigns(days)
        return planner

    def _schedule_campaigns(self, days: int) -> None:
        if not self.rings or len(self._victim_candidates) == 0:
            return
        if days >= 10:
            day_splits = split_days(days)
            campaign_days = [2, day_splits["validation"][-1], day_splits["test"][1]]
        else:
            campaign_days = [min(days, 1 + i) for i in range(min(days, 3))]
        case_num = 1
        for c_idx, day in enumerate(campaign_days):
            for r_idx, ring in enumerate(self.rings):
                hour = 10 + (r_idx * 2 + c_idx) % 8
                ts_us = (
                    self._start_us
                    + (day - 1) * DAY_US
                    + hour * HOUR_US
                    + int(self._rng.integers(60, 1800)) * 1_000_000
                )
                amt = int(self._rng.integers(15_000, 40_001)) * 100
                mode = "hold_some" if c_idx == len(campaign_days) - 1 else "full"
                self._add_event(
                    PlannedHop(
                        ts_us,
                        f"S{case_num:04d}",
                        -1,
                        ring.mule_l1,
                        amt,
                        "P2P",
                        "theft",
                        r_idx,
                        mode,
                    )
                )
                case_num += 1

    def _add_event(self, hop: PlannedHop) -> None:
        if hop.ts_us >= self._end_us:
            return
        offset = hop.ts_us - self._start_us
        bucket = self._pending.setdefault(
            (int(offset // DAY_US) + 1, int((offset % DAY_US) // HOUR_US)), []
        )
        bucket.append(hop)
        bucket.sort(key=lambda h: h.ts_us)

    def pop_hour_events(self, day: int, hour: int) -> list[PlannedHop]:
        return self._pending.pop((day, hour), [])

    def pick_victim(self, clean_balances: np.ndarray, min_needed: int) -> int | None:
        cands = self._victim_candidates
        if len(cands) == 0:
            return None
        eligible = cands[clean_balances[cands] >= min_needed]
        if len(eligible) > 0:
            return int(self._rng.choice(eligible))
        best = int(cands[int(np.argmax(clean_balances[cands]))])
        return best if clean_balances[best] >= 100 else None

    def enqueue_followup(self, theft: PlannedHop, actual_amt: int) -> None:
        """Schedule L1 -> L2 -> cashout -> CASH_* / shop P2M using the actual stolen amount."""
        if actual_amt < 1_000:
            return
        ring = self.rings[theft.ring_idx]
        fwd = actual_amt if theft.follow_mode == "full" else (actual_amt * 80 // 100 // 100) * 100
        part_a = (fwd * 55 // 100 // 100) * 100
        for idx, (l2, part) in enumerate(
            ((ring.mule_l2[0], part_a), (ring.mule_l2[1], fwd - part_a))
        ):
            if part < 100:
                continue
            t_l2 = theft.ts_us + int(self._rng.integers(5, 25)) * 60_000_000
            self._add_event(
                PlannedHop(t_l2, theft.case_id, ring.mule_l1, l2, part, "P2P", "forward")
            )
            if theft.follow_mode == "hold_some" and idx == 1:
                continue
            if idx == 0:
                to_co = (part * 85 // 100 // 100) * 100
                t_co = t_l2 + int(self._rng.integers(10, 40)) * 60_000_000
                self._add_event(
                    PlannedHop(t_co, theft.case_id, l2, ring.cashout, to_co, "P2P", "forward")
                )
                sink = self._pop.cash_sink_idx[str(self._pop.bank_ids[ring.cashout])]
                t_atm = t_co + int(self._rng.integers(10, 45)) * 60_000_000
                self._add_event(
                    PlannedHop(
                        t_atm, theft.case_id, ring.cashout, sink, to_co, "ATM_CASHOUT", "forward"
                    )
                )
            else:
                shop = int(self._rng.choice(self._shop_candidates))
                spend = (part * 70 // 100 // 100) * 100
                t_shop = t_l2 + int(self._rng.integers(15, 55)) * 60_000_000
                self._add_event(
                    PlannedHop(t_shop, theft.case_id, l2, shop, spend, "P2M", "forward")
                )
