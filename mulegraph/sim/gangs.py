"""Fraud rings, scam campaigns, cross-bank layering, and bounded splits (#31 / #104)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from mulegraph.eval.split import split_days
from mulegraph.sim.config import SimConfig
from mulegraph.sim.ledger import TaintLedger
from mulegraph.sim.personas import DAY_US, HOUR_US, Population

SCAM_TYPES = ("digital_arrest", "investment", "job")
MULE_SOURCES = ("student", "sold", "dormant")
SOURCE_PERSONAS: dict[str, tuple[str, ...]] = {
    "student": ("student",),
    "sold": ("salaried", "elderly"),
    "dormant": ("salaried", "elderly", "student"),
}
SOURCE_AGE_DAYS: dict[str, tuple[int, int]] = {
    "student": (3, 30),
    "sold": (30, 365),
    "dormant": (180, 730),
}
SOURCE_INIT_BALANCE_PAISE: dict[str, tuple[int, int]] = {
    "student": (20_000, 100_000),
    "sold": (10_000, 100_000),
    "dormant": (0, 50_000),
}
MULE_HANDOVER_KEEP_PAISE: dict[str, int] = {
    "student": 100_000,
    "sold": 50_000,
    "dormant": 50_000,
}

TOY_RING_COUNT = 3
MAX_MULE_PAIR_TXNS_7D = 7


def _split_round_chunks(total: int, chunk: int) -> list[int]:
    """Split total into exact `chunk`-sized pieces plus any >=100 paisa remainder."""
    if total < 100:
        return []
    n_full, rem = divmod(total, chunk)
    parts = [chunk] * n_full
    if rem >= 100:
        parts.append(rem)
    return parts


def _split_bounded(
    total: int,
    cap: int,
    rng: np.random.Generator,
    min_parts: int = 2,
    floor: int = 500_000,
    max_extra_parts: int = 2,
) -> list[int]:
    """Split total paise into parts in [floor, cap] when total >= floor."""
    if total < 100:
        return []
    if total <= cap and (min_parts <= 1 or total < 2 * floor):
        return [total]
    max_k = max(1, total // floor)
    min_k = max(min(min_parts, max_k), (total + cap - 1) // cap)
    k = min_k
    if max_k > min_k and total >= 2 * floor and max_extra_parts > 0:
        k = int(rng.integers(min_k, min(max_k, min_k + max_extra_parts) + 1))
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
    part_floor = min(floor, min(parts))
    # Jitter pairs widely within [part_floor, cap] so split sizes look irregular.
    for _ in range(3 * k):
        i, j = int(rng.integers(0, k)), int(rng.integers(0, k))
        if i == j:
            continue
        room = min(parts[i] - part_floor, cap - parts[j])
        if room >= 100:
            shift = int(rng.integers(1, room // 100 + 1)) * 100
            parts[i] -= shift
            parts[j] += shift
    rng.shuffle(parts)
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
    case_idx: int = 0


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
        *,
        cfg: SimConfig | None = None,
        mule_sources: dict[int, str] | None = None,
        mule_recruited_us: dict[int, int] | None = None,
    ) -> None:
        self.rings = rings
        self.mule_sources: dict[int, str] = mule_sources or {}
        self.mule_recruited_us: dict[int, int] = mule_recruited_us or {}
        self._pending: dict[tuple[int, int], list[PlannedHop]] = {}
        self._victim_of_case: dict[str, int] = {}
        self._mule_pair_ts: dict[tuple[int, int], list[int]] = {}
        self._victim_pools = victim_pools
        self._all_victims = all_victims
        self._shop_candidates = shop_candidates
        self._pop = pop
        self._level = level
        resolved = cfg or SimConfig.for_level(level)
        self._split_min = resolved.split_min_paise
        self._split_cap = resolved.split_cap_paise
        self._delay_med = resolved.delay_median_min
        self._hops_min = resolved.hops_min
        self._hops_max = resolved.hops_max
        self._days = days
        self._start_us = start_us
        self._end_us = start_us + days * DAY_US
        self._rng = rng

    @property
    def n_rings(self) -> int:
        return len(self.rings)

    def min_theft_paise(self, scam_type: str) -> int:
        return 1_000_00 if scam_type == "job" else self._split_min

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
        cfg: SimConfig | None = None,
    ) -> GangPlanner:
        resolved = cfg or SimConfig.for_level(level)
        n_reg = pop.n_regular
        eligible = np.flatnonzero(np.isin(pop.personas[:n_reg], ["student", "salaried", "elderly"]))

        is_toy = n_reg <= 500 or days < 20
        target_rings = TOY_RING_COUNT if is_toy else max(6, min(80, round(0.0035 * n_reg)))
        max_possible = len(eligible) // 4
        n_rings = min(target_rings, max_possible)

        by_bank_persona: dict[str, dict[str, list[int]]] = {}
        for idx in rng.permutation(eligible):
            i = int(idx)
            b = str(pop.bank_ids[i])
            p = str(pop.personas[i])
            by_bank_persona.setdefault(b, {}).setdefault(p, []).append(i)
        avail_banks = sorted(by_bank_persona)

        def pop_member(preferred_personas: tuple[str, ...], used_banks: set[str]) -> int | None:
            fresh_banks = [b for b in avail_banks if b not in used_banks]
            all_banks = fresh_banks + [b for b in avail_banks if b in used_banks]
            for personas in (preferred_personas, ("student", "salaried", "elderly")):
                for b in all_banks:
                    b_pools = by_bank_persona.get(b, {})
                    for p in personas:
                        grp = b_pools.get(p)
                        if grp:
                            return grp.pop()
            return None

        # Start times: toy spans train, validation, and test; full runs spread across 1-42.
        if is_toy:
            if days >= 10:
                parts = split_days(days)
                toy_starts = [2, parts["validation"][-1], parts["test"][1]]
                start_days = [toy_starts[i % len(toy_starts)] for i in range(n_rings)]
            else:
                start_days = [1 + (i % min(3, days)) for i in range(n_rings)]
        else:
            day_splits = split_days(days)
            test_start = day_splits["test"][0]
            late_start = max(test_start, days - 4)
            n_late = max(1, n_rings // 3)
            early_days = rng.integers(2, max(3, test_start), size=n_rings - n_late)
            late_days = rng.integers(test_start, late_start + 1, size=n_late)
            start_days = [int(d) for d in np.concatenate([early_days, late_days])]
            rng.shuffle(start_days)

        rings: list[RingSpec] = []
        ring_set: set[int] = set()
        mule_sources: dict[int, str] = {}
        mule_recruited_us: dict[int, int] = {}
        for r_idx in range(n_rings):
            size = 4 if (is_toy or r_idx % 2 == 0) else 5
            members: list[int] = []
            member_sources: list[str] = []
            used_banks: set[str] = set()
            for slot_idx in range(size):
                src_type = MULE_SOURCES[(r_idx + slot_idx) % len(MULE_SOURCES)]
                picked = pop_member(SOURCE_PERSONAS[src_type], used_banks)
                if picked is None:
                    break
                members.append(picked)
                member_sources.append(src_type)
                used_banks.add(str(pop.bank_ids[picked]))
            if len(members) < 4:
                break

            ring_set.update(members)
            l1 = members[0]
            co = members[-1]
            l2s = tuple(members[1:-1])
            s_day = start_days[r_idx]
            # Recruit on s_day morning (02:00-08:59) so pre-handover drains fit before 10:00+.
            recruited_us = start_us + (s_day - 1) * DAY_US + int(rng.integers(2, 9)) * HOUR_US
            for m_idx, src_type in zip(members, member_sources, strict=True):
                mule_sources[m_idx] = src_type
                mule_recruited_us[m_idx] = recruited_us
                if resolved.mule_age_min_days is None or resolved.mule_age_max_days is None:
                    age_lo, age_hi = SOURCE_AGE_DAYS[src_type]
                elif resolved.mule_age_min_days >= 180 and float(rng.random()) < 0.15:
                    # "Mostly over 180d / 1y": small tail of younger accounts.
                    age_lo = max(1, resolved.mule_age_min_days // 12)
                    age_hi = resolved.mule_age_min_days - 1
                else:
                    age_lo, age_hi = resolved.mule_age_min_days, resolved.mule_age_max_days
                age_days = int(rng.integers(age_lo, age_hi + 1))
                # Count account age back from the day of recruitment, not from Day 1.
                pop.opened_at_us[m_idx] = recruited_us - age_days * DAY_US
                bal_lo, bal_hi = SOURCE_INIT_BALANCE_PAISE[src_type]
                if src_type == "sold" and s_day >= 8 and float(rng.random()) < 0.45:
                    bal_lo, bal_hi = 200_000, 2_000_000
                elif src_type == "dormant" and resolved.camouflage > 0.50:
                    bal_lo, bal_hi = 500_000, 2_000_000
                pop.initial_balances[m_idx] = (
                    int(rng.integers(bal_lo // 100, bal_hi // 100 + 1)) * 100
                )

            ring_id = f"R{r_idx + 1:03d}"
            ledger.assign_role(l1, "mule_l1", ring_id, recruited_us)
            for l2 in l2s:
                ledger.assign_role(l2, "mule_l2", ring_id, recruited_us)
            ledger.assign_role(co, "cashout", ring_id, recruited_us)
            scam_type = SCAM_TYPES[r_idx % len(SCAM_TYPES)]
            rings.append(RingSpec(ring_id, scam_type, s_day, recruited_us, l1, l2s, co))

        pre_opened = pop.opened_at_us[:n_reg] < start_us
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
            cfg=resolved,
            mule_sources=mule_sources,
            mule_recruited_us=mule_recruited_us,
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
                toy_days = (2, day_splits["validation"][-1], day_splits["test"][1])
                c_days = [d for d in toy_days if d >= ring.start_day]
            else:
                n_cases = 2 if ring.start_day >= self._days - 5 else 3
                if self._level >= 4:
                    avail_days = max(0, self._days - ring.start_day)
                    step = max(7, avail_days // max(1, n_cases)) if avail_days >= 7 else 0
                    c_days = sorted(
                        {
                            min(
                                self._days,
                                ring.start_day + step * i + int(self._rng.integers(0, 3)),
                            )
                            for i in range(n_cases)
                        }
                    )
                else:
                    c_days = sorted(
                        {
                            min(self._days, ring.start_day + int(self._rng.integers(0, 4)) * i)
                            for i in range(n_cases)
                        }
                    )

            receivers = (ring.mule_l1, *ring.mule_l2)
            if self._hops_max == 1 and len(c_days) < len(receivers):
                c_days = c_days + [c_days[-1]] * (len(receivers) - len(c_days))
            for c_idx, day in enumerate(c_days):
                case_id = f"S{case_num:04d}"
                case_num += 1
                mode = "hold_some" if c_idx == len(c_days) - 1 else "full"
                if self._level >= 4:
                    # Cap each campaign's volume relative to split_cap so L4/L5 rings forward
                    # money smoothly in <= MAX_MULE_PAIR_TXNS_7D hops per week without repeating
                    # the same mule-to-mule pair 10+ times.
                    if ring.scam_type == "digital_arrest":
                        n_pay = 1
                        lo = 4_000_000 if self._level == 4 else 2_200_000
                        hi = 6_500_000 if self._level == 4 else 3_300_000
                    elif ring.scam_type == "investment":
                        n_pay = 2
                        lo = 1_500_000 if self._level == 4 else 800_000
                        hi = 3_000_000 if self._level == 4 else 1_600_000
                    else:
                        n_pay = 2
                        lo = 300_000
                        hi = 1_500_000 if self._level == 4 else 1_000_000
                elif ring.scam_type == "digital_arrest":
                    n_pay, lo, hi = int(self._rng.integers(1, 4)), 5_000_000, 20_000_000
                elif ring.scam_type == "investment":
                    n_pay, lo, hi = int(self._rng.integers(2, 5)), 1_000_000, 12_000_000
                    if self._split_min == self._split_cap:
                        lo = max(lo, self._split_min)
                else:
                    n_pay, lo, hi = int(self._rng.integers(2, 5)), 200_000, 2_500_000
                    if self._split_min == self._split_cap:
                        n_pay = 1

                for p_i in range(n_pay):
                    offset_days = (
                        int(self._rng.integers(p_i, p_i + 2))
                        if p_i > 0 and ring.scam_type == "investment"
                        else 0
                    )
                    p_day = min(self._days, day + offset_days)
                    hour = int(self._rng.integers(9, 21))
                    ts_us = (
                        self._start_us
                        + (p_day - 1) * DAY_US
                        + hour * HOUR_US
                        + int(self._rng.integers(60, 3540)) * 1_000_000
                    )
                    amt = int(self._rng.integers(lo // 100, hi // 100 + 1)) * 100
                    dst_mule = (
                        ring.mule_l1 if self._hops_max > 1 else receivers[c_idx % len(receivers)]
                    )
                    self._add_event(
                        PlannedHop(
                            ts_us,
                            case_id,
                            -1,
                            dst_mule,
                            amt,
                            "P2P",
                            "theft",
                            r_idx,
                            mode,
                            ring.scam_type,
                            c_idx,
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
        self,
        clean_balances: np.ndarray,
        min_needed: int,
        *,
        scam_type: str = "digital_arrest",
        case_id: str = "",
    ) -> int | None:
        if case_id and case_id in self._victim_of_case:
            victim = self._victim_of_case[case_id]
            return victim if clean_balances[victim] >= min_needed else None

        roll = float(self._rng.random())
        if scam_type == "digital_arrest":
            preferred = "elderly" if roll < 0.85 else "salaried"
        elif scam_type == "investment":
            preferred = "salaried" if roll < 0.85 else "elderly"
        else:
            preferred = "student" if roll < 0.55 else "salaried"

        chosen: int | None = None
        for pool in (
            self._victim_pools.get(preferred, np.array([], dtype=np.int64)),
            self._all_victims,
        ):
            if len(pool) == 0:
                continue
            eligible = pool[clean_balances[pool] >= min_needed]
            if len(eligible) > 0:
                chosen = int(self._rng.choice(eligible))
                break
        if chosen is None and len(self._all_victims) > 0:
            best = int(self._all_victims[int(np.argmax(clean_balances[self._all_victims]))])
            if clean_balances[best] >= 100:
                chosen = best
        if chosen is not None and case_id:
            self._victim_of_case[case_id] = chosen
        return chosen

    def _hop_delay_us(self, fast: bool = False) -> int:
        later_med = max(min(self._delay_med, 60.0), self._delay_med / 4.0)
        med = (
            later_med
            if fast
            else min(self._delay_med, 240 if self._days <= 14 else self._delay_med)
        )
        # Wider log-normal spread makes dwell times irregular across hops (#153).
        floor_min = min(10.0, max(1.0, med * 0.3))
        mins = float(
            np.clip(
                np.exp(self._rng.normal(np.log(max(5, med)), 0.80)),
                floor_min,
                max(60.0, med * 3.0),
            )
        )
        return int(round(mins * 60)) * 1_000_000

    def _pair_count_7d(self, src: int, dst: int, ts_us: int) -> int:
        window = 7 * DAY_US
        return sum(1 for t in self._mule_pair_ts.get((src, dst), ()) if abs(ts_us - t) <= window)

    def _record_pair(self, src: int, dst: int, ts_us: int) -> None:
        self._mule_pair_ts.setdefault((src, dst), []).append(ts_us)

    def _pick_l2(
        self,
        src: int,
        candidates: tuple[int, ...] | list[int],
        ts_us: int,
        prefer_offset: int,
    ) -> int | None:
        n = len(candidates)
        if n == 0:
            return None
        rotated = [
            candidates[(prefer_offset + k) % n]
            for k in range(n)
            if candidates[(prefer_offset + k) % n] != src
        ]
        eligible = [
            (self._pair_count_7d(src, dst, ts_us), pos, dst)
            for pos, dst in enumerate(rotated)
            if self._pair_count_7d(src, dst, ts_us) < MAX_MULE_PAIR_TXNS_7D
        ]
        if not eligible:
            return None
        eligible.sort(key=lambda item: (item[0], item[1]))
        return eligible[0][2]

    def enqueue_followup(self, theft: PlannedHop, actual_amt: int) -> None:
        """Schedule bounded multi-hop layering: L1 -> L2(s) -> cashout -> CASH_* / shop P2M."""
        if actual_amt < 1_000:
            return
        ring = self.rings[theft.ring_idx]
        hold_ratio = int(self._rng.integers(68, 90))
        if theft.follow_mode == "full":
            fwd = actual_amt
        elif self._split_min == self._split_cap and actual_amt >= self._split_cap:
            fwd = max(
                self._split_cap,
                (actual_amt * hold_ratio // 100 // self._split_cap) * self._split_cap,
            )
        else:
            fwd = (actual_amt * hold_ratio // 100 // 100) * 100
        min_l1_parts = 1 if self._hops_max == 1 else max(2, len(ring.mule_l2))
        if theft.scam_type != "job" or fwd // self._split_min >= min_l1_parts:
            split_floor = self._split_min
        elif self._hops_max == 2:
            split_floor = max(100_000, (fwd // min_l1_parts // 100) * 100)
        else:
            split_floor = min(self._split_min, 100_000)
        extra_parts = 0 if self._hops_max == 2 else 2
        if self._split_min == self._split_cap:
            l1_splits = _split_round_chunks(fwd, self._split_cap)
        else:
            l1_splits = _split_bounded(
                fwd,
                self._split_cap,
                self._rng,
                min_parts=min_l1_parts,
                floor=split_floor,
                max_extra_parts=extra_parts,
            )
        t_cur = theft.ts_us

        for idx, part in enumerate(l1_splits):
            if self._hops_max == 1:
                # Level 1: 1 hop from theft receiver directly to cashout or shop.
                if (
                    theft.follow_mode == "hold_some"
                    and len(l1_splits) > 1
                    and idx == len(l1_splits) - 1
                ):
                    continue
                cur_holder = theft.dst
                t_holder = t_cur
            elif self._level >= 4:
                # Rotate the entry L2 per campaign (preserving exact hop depth within a case)
                # and fall back to another ring L2 only if the weekly pair limit is reached.
                m = len(ring.mule_l2)
                entry_l2 = ring.mule_l2[theft.case_idx % m]
                t_l2 = t_cur + self._hop_delay_us(fast=(self._days <= 14))
                if self._pair_count_7d(ring.mule_l1, entry_l2, t_l2) < MAX_MULE_PAIR_TXNS_7D:
                    l2 = entry_l2
                else:
                    l2 = self._pick_l2(ring.mule_l1, ring.mule_l2, t_l2, theft.case_idx + 1)
                if l2 is None:
                    continue
                self._add_event(
                    PlannedHop(t_l2, theft.case_id, ring.mule_l1, l2, part, "P2P", "forward")
                )
                self._record_pair(ring.mule_l1, l2, t_l2)
                if (
                    theft.follow_mode == "hold_some"
                    and len(l1_splits) > 1
                    and idx == len(l1_splits) - 1
                ):
                    continue

                cur_holder = l2
                t_holder = t_l2
                if self._hops_min >= 3 and m >= 2:
                    l2_pos = ring.mule_l2.index(l2)
                    others = [ring.mule_l2[(l2_pos + off) % m] for off in range(1, m)]
                    if self._hops_max >= 4 and m >= 3:
                        steps = (
                            [others[0], others[1]]
                            if (idx <= 1 or float(self._rng.random()) < 0.65)
                            else [others[0]]
                        )
                    elif len(others) >= 2:
                        steps = [others[idx % 2]]
                    else:
                        steps = [others[0]]
                    for next_l2 in steps:
                        next_ts = t_holder + self._hop_delay_us(fast=True)
                        if (
                            self._pair_count_7d(cur_holder, next_l2, next_ts)
                            >= MAX_MULE_PAIR_TXNS_7D
                        ):
                            alt = self._pick_l2(
                                cur_holder,
                                [x for x in ring.mule_l2 if x != l2 and x != cur_holder],
                                next_ts,
                                idx,
                            )
                            if alt is None:
                                break
                            next_l2 = alt
                        t_holder = next_ts
                        self._add_event(
                            PlannedHop(
                                t_holder,
                                theft.case_id,
                                cur_holder,
                                next_l2,
                                part,
                                "P2P",
                                "forward",
                            )
                        )
                        self._record_pair(cur_holder, next_l2, t_holder)
                        cur_holder = next_l2
                elif (
                    self._hops_max >= 3
                    and m >= 2
                    and (idx == 0 or float(self._rng.random()) < 0.45)
                ):
                    next_ts = t_holder + self._hop_delay_us(fast=True)
                    next_l2 = self._pick_l2(
                        cur_holder, [x for x in ring.mule_l2 if x != cur_holder], next_ts, idx + 1
                    )
                    if next_l2 is not None:
                        t_holder = next_ts
                        self._add_event(
                            PlannedHop(
                                t_holder,
                                theft.case_id,
                                cur_holder,
                                next_l2,
                                part,
                                "P2P",
                                "forward",
                            )
                        )
                        self._record_pair(cur_holder, next_l2, t_holder)
                        cur_holder = next_l2
            else:
                if self._hops_min >= 3:
                    # Distinct L2 chain with no 2-cycles; spread across L2[1]/L2[2] on 3-L2 rings.
                    l2 = ring.mule_l2[0]
                    t_l2 = t_cur + self._hop_delay_us(fast=(self._days <= 14))
                    self._add_event(
                        PlannedHop(t_l2, theft.case_id, ring.mule_l1, l2, part, "P2P", "forward")
                    )
                    if (
                        theft.follow_mode == "hold_some"
                        and len(l1_splits) > 1
                        and idx == len(l1_splits) - 1
                    ):
                        continue

                    cur_holder = l2
                    t_holder = t_l2
                    if self._hops_max >= 4 and len(ring.mule_l2) >= 3:
                        steps = [1, 2] if (idx <= 1 or float(self._rng.random()) < 0.65) else [1]
                    elif len(ring.mule_l2) >= 3:
                        steps = [1] if idx % 2 == 0 else [2]
                    elif len(ring.mule_l2) >= 2:
                        steps = [1]
                    else:
                        steps = []
                    for step in steps:
                        next_l2 = ring.mule_l2[step]
                        t_holder = t_holder + self._hop_delay_us(fast=True)
                        self._add_event(
                            PlannedHop(
                                t_holder,
                                theft.case_id,
                                cur_holder,
                                next_l2,
                                part,
                                "P2P",
                                "forward",
                            )
                        )
                        cur_holder = next_l2
                else:
                    l2 = ring.mule_l2[idx % len(ring.mule_l2)]
                    t_l2 = t_cur + self._hop_delay_us(fast=(self._days <= 14))
                    self._add_event(
                        PlannedHop(t_l2, theft.case_id, ring.mule_l1, l2, part, "P2P", "forward")
                    )
                    if (
                        theft.follow_mode == "hold_some"
                        and len(l1_splits) > 1
                        and idx == len(l1_splits) - 1
                    ):
                        continue

                    cur_holder = l2
                    t_holder = t_l2
                    # Optional second L2 hop on level 3 multi-L2 rings before cashout/shop.
                    if (
                        self._hops_max >= 3
                        and len(ring.mule_l2) >= 2
                        and (idx == 0 or float(self._rng.random()) < 0.45)
                    ):
                        next_l2 = ring.mule_l2[(idx + 1) % len(ring.mule_l2)]
                        t_holder = t_holder + self._hop_delay_us(fast=True)
                        self._add_event(
                            PlannedHop(
                                t_holder,
                                theft.case_id,
                                cur_holder,
                                next_l2,
                                part,
                                "P2P",
                                "forward",
                            )
                        )
                        cur_holder = next_l2

            to_cashout = (
                True if idx == 0 else (False if idx == 1 else float(self._rng.random()) < 0.55)
            )
            part_floor = self._split_min if part >= self._split_min else split_floor
            first_hop_delay = self._hops_max == 1
            if to_cashout and self._level >= 4:
                if self._pair_count_7d(cur_holder, ring.cashout, t_holder) >= MAX_MULE_PAIR_TXNS_7D:
                    to_cashout = False
            if to_cashout:
                out_chunks = (
                    _split_round_chunks(part, self._split_cap)
                    if self._split_min == self._split_cap
                    else _split_bounded(
                        part, self._split_cap, self._rng, min_parts=1, floor=part_floor
                    )
                )
                for chunk in out_chunks:
                    t_co = t_holder + self._hop_delay_us(fast=not first_hop_delay)
                    if (
                        self._level >= 4
                        and self._pair_count_7d(cur_holder, ring.cashout, t_co)
                        >= MAX_MULE_PAIR_TXNS_7D
                    ):
                        shop = int(self._rng.choice(self._shop_candidates))
                        self._add_event(
                            PlannedHop(
                                t_co, theft.case_id, cur_holder, shop, chunk, "P2M", "forward"
                            )
                        )
                        continue
                    self._add_event(
                        PlannedHop(
                            t_co, theft.case_id, cur_holder, ring.cashout, chunk, "P2P", "forward"
                        )
                    )
                    if self._level >= 4:
                        self._record_pair(cur_holder, ring.cashout, t_co)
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
                if self._split_min == self._split_cap and part == self._split_cap:
                    shop_chunks = [part]
                else:
                    spend_pct = int(self._rng.integers(68, 98))
                    spend = (
                        part
                        if part <= part_floor
                        else max(part_floor, (part * spend_pct // 100 // 100) * 100)
                    )
                    shop_chunks = (
                        _split_round_chunks(spend, self._split_cap)
                        if self._split_min == self._split_cap
                        else _split_bounded(
                            spend, self._split_cap, self._rng, min_parts=1, floor=part_floor
                        )
                    )
                for chunk in shop_chunks:
                    t_shop = t_holder + self._hop_delay_us(fast=not first_hop_delay)
                    self._add_event(
                        PlannedHop(t_shop, theft.case_id, cur_holder, shop, chunk, "P2M", "forward")
                    )
