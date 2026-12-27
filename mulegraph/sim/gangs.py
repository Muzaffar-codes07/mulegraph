"""Fraud rings, scam campaigns, cross-bank layering, and bounded splits (#31 / #104)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from mulegraph.eval.split import split_days
from mulegraph.sim.ledger import TaintLedger
from mulegraph.sim.personas import DAY_US, HOUR_US, Population

SCAM_TYPES = ("digital_arrest", "investment", "job")

# Split caps (paise) and median forwarding delays (minutes) per difficulty level (#104).
LEVEL_SPLIT_CAP_PAISE = {
    1: 5_000_000,  # ₹50,000
    2: 2_000_000,  # ₹20,000
    3: 1_500_000,  # ₹15,000
    4: 1_000_000,  # ₹10,000
    5: 500_000,  # ₹5,000
}
LEVEL_DELAY_MEDIAN_MIN = {1: 10, 2: 60, 3: 240, 4: 720, 5: 2160}
TOY_RING_COUNT = 3


def _split_bounded(total: int, cap: int, rng: np.random.Generator, min_parts: int = 2) -> list[int]:
    """Split whole-rupee total paise into parts all <= cap without an oversized remainder."""
    if total < 100:
        return []
    if total <= cap and min_parts <= 1:
        return [total]
    k = max(min_parts if total >= min_parts * 100 else 1, (total + cap - 1) // cap)
    base = (total // k // 100) * 100
    parts = [base] * k
    rem = total - base * k
    idx = 0
    while rem >= 100:
        if parts[idx] + 100 <= cap:
            parts[idx] += 100
            rem -= 100
        idx = (idx + 1) % k
    if rem:
        for i in range(k):
            if parts[i] + rem <= cap:
                parts[i] += rem
                break
    # Jitter pairs within [100, cap] so splits look uneven rather than identical.
    for _ in range(k):
        i, j = int(rng.integers(0, k)), int(rng.integers(0, k))
        if i == j:
            continue
        room = min(parts[i] - 100, cap - parts[j])
        if room >= 100:
            shift = int(rng.integers(1, room // 100 + 1)) * 100
            parts[i] -= shift
            parts[j] += shift
    return [p for p in parts if p >= 100]


@dataclass(frozen=True)
class RingSpec:
    ring_id: str
    scam_type: str
    start_day: int
    recruited_us: int
    mule_l1: int
    mule_l2: tuple[int, ...]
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
    scam_type: str = "digital_arrest"


class GangPlanner:
    """Recruits multi-bank fraud rings and schedules multi-layer scam chains."""

    def __init__(
        self,
        rings: list[RingSpec],
        victim_pools: dict[str, np.ndarray],
        all_victims: np.ndarray,
        shop_candidates: np.ndarray,
        pop: Population,
        level: int,
        days: int,
        start_us: int,
        rng: np.random.Generator,
    ) -> None:
        self.rings = rings
        self._pending: dict[tuple[int, int], list[PlannedHop]] = {}
        self._victim_pools = victim_pools
        self._all_victims = all_victims
        self._shop_candidates = shop_candidates
        self._pop = pop
        self._level = level
        self._split_cap = LEVEL_SPLIT_CAP_PAISE.get(level, 1_500_000)
        self._delay_med = LEVEL_DELAY_MEDIAN_MIN.get(level, 240)
        self._days = days
        self._start_us = start_us
        self._end_us = start_us + days * DAY_US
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
        *,
        level: int = 3,
    ) -> GangPlanner:
        n_reg = pop.n_regular
        pre_opened = pop.opened_at_us[:n_reg] < start_us
        eligible = np.flatnonzero(
            pre_opened & np.isin(pop.personas[:n_reg], ["student", "salaried"])
        )
        if len(eligible) < TOY_RING_COUNT * 4:
            eligible = np.flatnonzero(
                pre_opened & np.isin(pop.personas[:n_reg], ["student", "salaried", "elderly"])
            )

        is_toy = n_reg <= 500 or days < 20
        target_rings = TOY_RING_COUNT if is_toy else max(6, min(80, round(0.0035 * n_reg)))
        max_possible = len(eligible) // 4
        n_rings = min(target_rings, max_possible)

        by_bank: dict[str, list[int]] = {}
        for idx in rng.permutation(eligible):
            by_bank.setdefault(str(pop.bank_ids[int(idx)]), []).append(int(idx))
        avail_banks = [b for b, grp in by_bank.items() if grp]

        # Start times: toy spans early days 1-3 so every split sees all 3 rings;
        # full runs spread across days 2..days-3 with >= 25% starting in test days.
        if is_toy:
            start_days = [1 + (i % min(3, days)) for i in range(n_rings)]
        else:
            day_splits = split_days(days)
            test_start = day_splits["test"][0]
            late_start = max(test_start, days - 3)
            n_late = max(1, n_rings // 3)
            early_days = rng.integers(2, max(3, test_start), size=n_rings - n_late)
            late_days = rng.integers(test_start, late_start + 1, size=n_late)
            start_days = [int(d) for d in np.concatenate([early_days, late_days])]
            rng.shuffle(start_days)

        rings: list[RingSpec] = []
        ring_set: set[int] = set()
        for r_idx in range(n_rings):
            size = 4 if (is_toy or r_idx % 2 == 0) else 5
            members: list[int] = []
            if len(avail_banks) >= 2:
                bank_order = rng.permutation(avail_banks).tolist()
                for b in bank_order:
                    if len(members) == size:
                        break
                    if by_bank[b]:
                        members.append(by_bank[b].pop())
            # Fill any remaining slots if some banks ran out of eligible accounts.
            if len(members) < size:
                for b in list(by_bank):
                    while by_bank[b] and len(members) < size:
                        members.append(by_bank[b].pop())
            avail_banks = [b for b, grp in by_bank.items() if grp]
            if len(members) < 4:
                break

            ring_set.update(members)
            l1 = members[0]
            co = members[-1]
            l2s = tuple(members[1:-1])
            s_day = start_days[r_idx]
            # Recruit on s_day morning (01:00-08:59) before any campaign fires (10:00+).
            recruited_us = start_us + (s_day - 1) * DAY_US + int(rng.integers(1, 9)) * HOUR_US
            ring_id = f"R{r_idx + 1:03d}"
            ledger.assign_role(l1, "mule_l1", ring_id, recruited_us)
            for l2 in l2s:
                ledger.assign_role(l2, "mule_l2", ring_id, recruited_us)
            ledger.assign_role(co, "cashout", ring_id, recruited_us)
            scam_type = SCAM_TYPES[r_idx % len(SCAM_TYPES)]
            rings.append(RingSpec(ring_id, scam_type, s_day, recruited_us, l1, l2s, co))

        victim_pools: dict[str, np.ndarray] = {}
        for persona in ("student", "salaried", "elderly"):
            victim_pools[persona] = np.array(
                [
                    int(i)
                    for i in np.flatnonzero(pre_opened & (pop.personas[:n_reg] == persona))
                    if int(i) not in ring_set
                ],
                dtype=np.int64,
            )
        all_victims = np.concatenate(list(victim_pools.values()))
        shops = np.concatenate([pop.shopkeeper_idx, pop.merchant_idx])
        planner = cls(
            rings=rings,
            victim_pools=victim_pools,
            all_victims=all_victims,
            shop_candidates=shops if len(shops) > 0 else all_victims,
            pop=pop,
            level=level,
            days=days,
            start_us=start_us,
            rng=rng,
        )
        planner._schedule_campaigns(is_toy)
        return planner

    def _schedule_campaigns(self, is_toy: bool) -> None:
        if not self.rings or len(self._all_victims) == 0:
            return
        day_splits = split_days(self._days) if self._days >= 10 else None
        case_num = 1

        for r_idx, ring in enumerate(self.rings):
            if is_toy and day_splits is not None:
                c_days = sorted(
                    {
                        max(ring.start_day, 2),
                        day_splits["validation"][-1],
                        day_splits["test"][1],
                    }
                )
            else:
                n_cases = 2 if ring.start_day >= self._days - 5 else 3
                c_days = sorted(
                    {
                        min(self._days, ring.start_day + int(self._rng.integers(0, 4)) * i)
                        for i in range(n_cases)
                    }
                )

            for c_idx, day in enumerate(c_days):
                case_id = f"S{case_num:04d}"
                case_num += 1
                mode = "hold_some" if c_idx == len(c_days) - 1 else "full"
                if ring.scam_type == "digital_arrest":
                    n_pay, lo, hi = int(self._rng.integers(1, 4)), 5_000_000, 20_000_000
                elif ring.scam_type == "investment":
                    n_pay, lo, hi = int(self._rng.integers(2, 5)), 1_000_000, 12_000_000
                else:
                    n_pay, lo, hi = int(self._rng.integers(2, 5)), 200_000, 2_500_000

                for p_i in range(n_pay):
                    p_day = min(self._days, day + (p_i if ring.scam_type == "investment" else 0))
                    hour = 10 + (r_idx * 2 + c_idx + p_i) % 9
                    ts_us = (
                        self._start_us
                        + (p_day - 1) * DAY_US
                        + hour * HOUR_US
                        + int(self._rng.integers(60, 3200)) * 1_000_000
                    )
                    amt = int(self._rng.integers(lo // 100, hi // 100 + 1)) * 100
                    self._add_event(
                        PlannedHop(
                            ts_us,
                            case_id,
                            -1,
                            ring.mule_l1,
                            amt,
                            "P2P",
                            "theft",
                            r_idx,
                            mode,
                            ring.scam_type,
                        )
                    )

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

    def pick_victim(
        self, clean_balances: np.ndarray, min_needed: int, *, scam_type: str = "digital_arrest"
    ) -> int | None:
        roll = float(self._rng.random())
        if scam_type == "digital_arrest":
            preferred = "elderly" if roll < 0.85 else "salaried"
        elif scam_type == "investment":
            preferred = "salaried" if roll < 0.85 else "elderly"
        else:
            preferred = "student" if roll < 0.55 else "salaried"

        for pool in (
            self._victim_pools.get(preferred, np.array([], dtype=np.int64)),
            self._all_victims,
        ):
            if len(pool) == 0:
                continue
            eligible = pool[clean_balances[pool] >= min_needed]
            if len(eligible) > 0:
                return int(self._rng.choice(eligible))
        if len(self._all_victims) == 0:
            return None
        best = int(self._all_victims[int(np.argmax(clean_balances[self._all_victims]))])
        return best if clean_balances[best] >= 100 else None

    def _hop_delay_us(self, fast: bool = False) -> int:
        med = (
            min(self._delay_med, 60)
            if fast
            else min(self._delay_med, 240 if self._days <= 14 else self._delay_med)
        )
        mins = float(
            np.clip(np.exp(self._rng.normal(np.log(max(5, med)), 0.55)), 5.0, max(30.0, med * 2.5))
        )
        return int(round(mins * 60)) * 1_000_000

    def enqueue_followup(self, theft: PlannedHop, actual_amt: int) -> None:
        """Schedule bounded multi-hop layering: L1 -> L2(s) -> cashout -> CASH_* / shop P2M."""
        if actual_amt < 1_000:
            return
        ring = self.rings[theft.ring_idx]
        fwd = actual_amt if theft.follow_mode == "full" else (actual_amt * 80 // 100 // 100) * 100
        l1_splits = _split_bounded(
            fwd, self._split_cap, self._rng, min_parts=max(2, len(ring.mule_l2))
        )
        t_cur = theft.ts_us

        for idx, part in enumerate(l1_splits):
            l2 = ring.mule_l2[idx % len(ring.mule_l2)]
            t_l2 = t_cur + self._hop_delay_us(fast=(self._days <= 14))
            self._add_event(
                PlannedHop(t_l2, theft.case_id, ring.mule_l1, l2, part, "P2P", "forward")
            )
            if theft.follow_mode == "hold_some" and idx == len(l1_splits) - 1:
                continue

            # Optional second L2 hop on multi-L2 rings before cashout/shop spend.
            cur_holder = l2
            t_holder = t_l2
            if len(ring.mule_l2) >= 2 and idx % 3 == 0:
                next_l2 = ring.mule_l2[(idx + 1) % len(ring.mule_l2)]
                t_holder = t_holder + self._hop_delay_us(fast=True)
                self._add_event(
                    PlannedHop(t_holder, theft.case_id, cur_holder, next_l2, part, "P2P", "forward")
                )
                cur_holder = next_l2

            if idx % 2 == 0:
                for chunk in _split_bounded(part, self._split_cap, self._rng, min_parts=1):
                    t_co = t_holder + self._hop_delay_us(fast=True)
                    self._add_event(
                        PlannedHop(
                            t_co, theft.case_id, cur_holder, ring.cashout, chunk, "P2P", "forward"
                        )
                    )
                    sink = self._pop.cash_sink_idx[str(self._pop.bank_ids[ring.cashout])]
                    t_atm = t_co + self._hop_delay_us(fast=True)
                    self._add_event(
                        PlannedHop(
                            t_atm,
                            theft.case_id,
                            ring.cashout,
                            sink,
                            chunk,
                            "ATM_CASHOUT",
                            "forward",
                        )
                    )
            else:
                shop = int(self._rng.choice(self._shop_candidates))
                spend = (part * 75 // 100 // 100) * 100
                for chunk in _split_bounded(spend, self._split_cap, self._rng, min_parts=1):
                    t_shop = t_holder + self._hop_delay_us(fast=True)
                    self._add_event(
                        PlannedHop(t_shop, theft.case_id, cur_holder, shop, chunk, "P2M", "forward")
                    )
