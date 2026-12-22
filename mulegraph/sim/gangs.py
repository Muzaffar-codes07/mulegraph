"""Scam rings, mule recruitment, difficulty-dial layering, and scheduled gang flows."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from mulegraph.sim.config import SimConfig
from mulegraph.sim.personas import DAY_US, HOUR_US, Population

SCAM_TYPES = ("digital_arrest", "investment", "job")

# Amount stolen per victim payment in paise (04 TRD)
SCAM_AMOUNT_RANGE: dict[str, tuple[int, int]] = {
    "digital_arrest": (5_000_000, 100_000_000),  # ₹50,000 - ₹10,00,000
    "investment": (1_000_000, 50_000_000),  # ₹10,000 - ₹5,00,000
    "job": (200_000, 5_000_000),  # ₹2,000 - ₹50,000
}


@dataclass(frozen=True)
class RingSpec:
    """One scam ring and its assigned accounts."""

    ring_id: str
    scam_type: str
    start_day: int
    recruited_at_us: int
    gang_idx: int
    l1_mules: list[int]
    l2_mules: list[int]
    cashouts: list[int]
    victims: list[int]
    n_hops: int


@dataclass(frozen=True)
class PlannedGangTransfer:
    """One scheduled gang-controlled transfer awaiting execution."""

    ts_us: int
    scam_case_id: str
    src_idx: int
    dst_idx: int
    amount_paise: int
    channel: str
    is_victim_payment: bool
    victim_account_id: str


@dataclass
class RingPlan:
    rings: list[RingSpec]
    role_by_idx: dict[int, str]
    ring_by_idx: dict[int, str]
    recruited_by_idx: dict[int, int]
    mule_set: set[int]
    dormant_mules: set[int]
    all_involved: set[int]
    scheduled_transfers: list[PlannedGangTransfer]
    victim_cases: list[tuple[str, int, int, int]]  # (case_id, ts_us, victim_idx, amount_paise)


def plan_rings(
    pop: Population,
    cfg: SimConfig,
    start_us: int,
    rng: np.random.Generator,
) -> RingPlan:
    """Recruit rings across multiple banks and schedule victim -> L1 -> L2 -> cashout flows."""
    n_rings = cfg.n_rings
    test_start_day = int(cfg.days * (1.0 - cfg.test_window_fraction))

    # For full runs (60-80 rings), guarantee at least 18 rings start in the test window.
    if cfg.toy:
        start_days = [1]
    else:
        n_test_rings = (
            max(18, int(round(n_rings * 0.30))) if n_rings >= 30 else max(1, n_rings // 3)
        )
        n_test_rings = min(n_rings, n_test_rings)
        n_train_rings = n_rings - n_test_rings
        train_days = rng.integers(1, max(2, test_start_day), size=n_train_rings)
        test_days = rng.integers(
            test_start_day, max(test_start_day + 1, cfg.days - 2), size=n_test_rings
        )
        start_days = [int(d) for d in np.concatenate([train_days, test_days])]
        rng.shuffle(start_days)

    role_by_idx: dict[int, str] = {}
    ring_by_idx: dict[int, str] = {}
    recruited_by_idx: dict[int, int] = {}
    mule_set: set[int] = set()
    dormant_mules: set[int] = set()
    all_involved: set[int] = set()
    rings: list[RingSpec] = []

    # Candidate pools excluding merchants
    available_regular = np.array(
        [i for i in range(pop.n_regular) if pop.personas[i] != "merchant"],
        dtype=np.int64,
    )
    rng.shuffle(available_regular)
    cursor = 0

    persona_pools: dict[str, list[int]] = {
        "elderly": [i for i in available_regular if pop.personas[i] == "elderly"],
        "salaried": [i for i in available_regular if pop.personas[i] == "salaried"],
        "student": [i for i in available_regular if pop.personas[i] == "student"],
        "shopkeeper": [i for i in available_regular if pop.personas[i] == "shopkeeper"],
    }
    persona_cursors = {k: 0 for k in persona_pools}

    def take_unique(count: int, prefer_other_bank_from: str | None = None) -> list[int]:
        nonlocal cursor
        picked: list[int] = []
        if prefer_other_bank_from is not None:
            scan = cursor
            while len(picked) < count and scan < len(available_regular):
                cand = int(available_regular[scan])
                if cand not in all_involved and str(pop.bank_ids[cand]) != prefer_other_bank_from:
                    picked.append(cand)
                    all_involved.add(cand)
                scan += 1
        while len(picked) < count and cursor < len(available_regular):
            cand = int(available_regular[cursor])
            cursor += 1
            if cand not in all_involved:
                picked.append(cand)
                all_involved.add(cand)
        return picked

    def take_victims(scam_type: str, count: int) -> list[int]:
        if scam_type == "digital_arrest":
            weights = [("elderly", 0.70), ("salaried", 0.30)]
        elif scam_type == "investment":
            weights = [("salaried", 0.85), ("shopkeeper", 0.15)]
        else:  # job
            weights = [("student", 0.60), ("salaried", 0.40)]

        picked: list[int] = []
        for _ in range(count):
            r = float(rng.random())
            target_p = weights[0][0] if r < weights[0][1] else weights[1][0]
            pool = persona_pools[target_p]
            p_cur = persona_cursors[target_p]
            chosen: int | None = None
            while p_cur < len(pool):
                cand = int(pool[p_cur])
                p_cur += 1
                if cand not in all_involved:
                    chosen = cand
                    all_involved.add(cand)
                    break
            persona_cursors[target_p] = p_cur
            if chosen is not None:
                picked.append(chosen)
            else:
                picked.extend(take_unique(1))
        return picked

    dormant_prob = (
        0.0 if cfg.level <= 1 else (0.15 if cfg.level == 2 else (0.25 if cfg.level <= 4 else 0.50))
    )

    # Size each ring so total mule+cashout share lands around 1.5-2.0% for full datasets
    for r_idx in range(n_rings):
        ring_id = f"R{r_idx + 1:03d}"
        scam_type = str(SCAM_TYPES[r_idx % len(SCAM_TYPES)])
        start_day = start_days[r_idx]
        recruited_us = (
            start_us + max(0, start_day - 1) * DAY_US + int(rng.integers(0, 12)) * HOUR_US
        )

        if cfg.toy:
            n_l1, n_l2, n_cash, n_vic = 2, 2, 1, 3
        else:
            # Vary ring structure while keeping mean ~5.0 accounts/ring (~1.75% of 20k)
            n_l1 = int(rng.choice([1, 2, 3], p=[0.25, 0.50, 0.25]))
            n_l2 = int(rng.choice([1, 2, 3], p=[0.25, 0.50, 0.25]))
            n_cash = 1 if rng.random() < 0.75 else 2
            n_vic = int(rng.integers(3, 6))

        gang_list = take_unique(1)
        l1_list = take_unique(n_l1)
        l1_bank = str(pop.bank_ids[l1_list[0]]) if l1_list else None
        l2_list = take_unique(n_l2, prefer_other_bank_from=l1_bank)
        cash_list = take_unique(n_cash)
        vic_list = take_victims(scam_type, n_vic)

        if not (gang_list and l1_list and l2_list and cash_list and vic_list):
            break

        gang_idx = gang_list[0]
        role_by_idx[gang_idx] = "gang"
        ring_by_idx[gang_idx] = ring_id

        for idx in l1_list:
            role_by_idx[idx] = "mule_l1"
            ring_by_idx[idx] = ring_id
            recruited_by_idx[idx] = recruited_us
            mule_set.add(idx)
            if not cfg.toy and rng.random() < dormant_prob:
                dormant_mules.add(idx)
            _adjust_mule_age(pop, idx, recruited_us, cfg, rng)

        for idx in l2_list:
            role_by_idx[idx] = "mule_l2"
            ring_by_idx[idx] = ring_id
            recruited_by_idx[idx] = recruited_us
            mule_set.add(idx)
            if not cfg.toy and rng.random() < dormant_prob:
                dormant_mules.add(idx)
            _adjust_mule_age(pop, idx, recruited_us, cfg, rng)

        for idx in cash_list:
            role_by_idx[idx] = "cashout"
            ring_by_idx[idx] = ring_id
            recruited_by_idx[idx] = recruited_us
            mule_set.add(idx)
            if not cfg.toy and rng.random() < dormant_prob:
                dormant_mules.add(idx)
            _adjust_mule_age(pop, idx, recruited_us, cfg, rng)

        for idx in vic_list:
            role_by_idx[idx] = "victim"
            ring_by_idx[idx] = ring_id

        n_hops = int(rng.integers(cfg.hops_min, cfg.hops_max + 1))
        rings.append(
            RingSpec(
                ring_id=ring_id,
                scam_type=scam_type,
                start_day=start_day,
                recruited_at_us=recruited_us,
                gang_idx=gang_idx,
                l1_mules=l1_list,
                l2_mules=l2_list,
                cashouts=cash_list,
                victims=vic_list,
                n_hops=n_hops,
            )
        )

    # Schedule scam cases and multi-hop layering transfers
    transfers: list[PlannedGangTransfer] = []
    victim_cases: list[tuple[str, int, int, int]] = []
    end_us = start_us + cfg.days * DAY_US - 60 * 1_000_000  # 1 min before end
    case_counter = 1

    mu_delay = float(np.log(max(1.0, cfg.delay_median_min)))
    sigma_delay = 0.55

    for ring in rings:
        lo_amt, hi_amt = SCAM_AMOUNT_RANGE[ring.scam_type]
        if cfg.toy:
            lo_amt, hi_amt = 2_000_000, 6_000_000  # ₹20,000 - ₹60,000 fits toy balances

        for v_i, v_idx in enumerate(ring.victims):
            case_id = f"S{case_counter:04d}"
            case_counter += 1

            # Spread victim payments across 1-3 days starting at ring.start_day
            v_day = min(cfg.days - 2, ring.start_day + (v_i % 2))
            v_hour = int(rng.integers(9, 21))
            v_min = int(rng.integers(0, 60))
            v_ts = start_us + v_day * DAY_US + v_hour * HOUR_US + v_min * 60_000_000
            if v_ts >= end_us:
                v_ts = max(start_us + HOUR_US, end_us - 4 * HOUR_US)

            raw_amt = int(rng.integers(lo_amt // 10_000, hi_amt // 10_000 + 1)) * 10_000
            # Cap stolen amount to victim's initial balance so non-negative balance holds
            max_victim = max(100_000, int(pop.initial_balances[v_idx] * 0.85))
            amount = min(raw_amt, max_victim)
            amount = max(100_000, (amount // 100) * 100)  # whole rupees in paise

            l1_dst = ring.l1_mules[v_i % len(ring.l1_mules)]
            transfers.append(
                PlannedGangTransfer(
                    ts_us=v_ts,
                    scam_case_id=case_id,
                    src_idx=v_idx,
                    dst_idx=l1_dst,
                    amount_paise=amount,
                    channel="P2P",
                    is_victim_payment=True,
                    victim_account_id=pop.account_ids[v_idx],
                )
            )
            victim_cases.append((case_id, v_ts, v_idx, amount))

            # Forward through hops respecting difficulty dial (delay, splits, hops)
            def sample_delay_us() -> int:
                d_min = float(np.clip(rng.lognormal(mu_delay, sigma_delay), 2.0, 72.0 * 60.0))
                return int(round(d_min * 60_000_000))

            def split_amount(total: int) -> list[int]:
                parts: list[int] = []
                rem = total
                while rem > 0:
                    if cfg.split_min_paise >= cfg.split_max_paise:
                        chunk = cfg.split_min_paise
                    else:
                        chunk = int(rng.integers(cfg.split_min_paise, cfg.split_max_paise + 1))
                        chunk = max(10_000, (chunk // 100) * 100)
                    take = min(rem, chunk)
                    parts.append(take)
                    rem -= take
                return parts

            # Build hop chain: L1 -> L2(s) -> (optional cashout account) -> CASH sink
            current_nodes: list[tuple[int, int, int]] = [(l1_dst, amount, v_ts)]
            hop_count = ring.n_hops

            for h in range(hop_count):
                next_nodes: list[tuple[int, int, int]] = []
                is_final_account_hop = h == hop_count - 1
                for src, amt, src_ts in current_nodes:
                    chunks = split_amount(amt)
                    for c_i, chunk_amt in enumerate(chunks):
                        nxt_ts = src_ts + sample_delay_us()
                        if nxt_ts >= end_us:
                            continue
                        if is_final_account_hop:
                            dst = ring.cashouts[c_i % len(ring.cashouts)]
                        elif h == 0:
                            dst = ring.l2_mules[c_i % len(ring.l2_mules)]
                        else:
                            # Extra layering hop between L2 mules for levels 3-5
                            candidates = [m for m in ring.l2_mules if m != src]
                            dst = (
                                candidates[c_i % len(candidates)]
                                if candidates
                                else ring.cashouts[0]
                            )
                        if dst == src:
                            continue
                        transfers.append(
                            PlannedGangTransfer(
                                ts_us=nxt_ts,
                                scam_case_id=case_id,
                                src_idx=src,
                                dst_idx=dst,
                                amount_paise=chunk_amt,
                                channel="P2P",
                                is_victim_payment=False,
                                victim_account_id="",
                            )
                        )
                        next_nodes.append((dst, chunk_amt, nxt_ts))
                current_nodes = next_nodes

            # Final cash-out (~80%): 75% ATM sink (CASH_*), 25% high-value merchant purchase (P2M)
            for src, amt, src_ts in current_nodes:
                if rng.random() <= 0.80:
                    out_ts = src_ts + sample_delay_us()
                    if out_ts < end_us:
                        if len(pop.merchant_idx) > 0 and rng.random() < 0.25:
                            dst_idx = int(rng.choice(pop.merchant_idx))
                            ch = "P2M"
                        else:
                            dst_idx = pop.cash_sink_idx[str(pop.bank_ids[src])]
                            ch = "ATM_CASHOUT"
                        transfers.append(
                            PlannedGangTransfer(
                                ts_us=out_ts,
                                scam_case_id=case_id,
                                src_idx=src,
                                dst_idx=dst_idx,
                                amount_paise=amt,
                                channel=ch,
                                is_victim_payment=False,
                                victim_account_id="",
                            )
                        )

    transfers.sort(key=lambda t: (t.ts_us, 0 if t.is_victim_payment else 1))
    return RingPlan(
        rings=rings,
        role_by_idx=role_by_idx,
        ring_by_idx=ring_by_idx,
        recruited_by_idx=recruited_by_idx,
        mule_set=mule_set,
        dormant_mules=dormant_mules,
        all_involved=all_involved,
        scheduled_transfers=transfers,
        victim_cases=victim_cases,
    )


def _adjust_mule_age(
    pop: Population,
    idx: int,
    reference_us: int,
    cfg: SimConfig,
    rng: np.random.Generator,
) -> None:
    lo = max(0, cfg.mule_age_min_days)
    hi = max(lo + 1, cfg.mule_age_max_days)
    age_days = int(rng.integers(lo, hi))
    pop.opened_at_us[idx] = reference_us - age_days * DAY_US
