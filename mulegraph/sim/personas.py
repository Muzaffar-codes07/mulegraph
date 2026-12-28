"""Account personas, balances, family links, recurring contacts, and daily habits (04 TRD)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from mulegraph.sim.banks import active_banks, cash_sink_id

HOUR_US = 3_600 * 1_000_000
DAY_US = 24 * HOUR_US

# Persona shares from 04 TRD (#104)
REGULAR_PERSONAS = ("student", "salaried", "shopkeeper", "elderly", "merchant")
PERSONA_WEIGHTS = (0.25, 0.35, 0.15, 0.15, 0.10)

# Initial balances in paise (whole rupees)
BALANCE_RANGE_PAISE: dict[str, tuple[int, int]] = {
    "student": (200_000, 1_500_000),
    "salaried": (2_000_000, 15_000_000),
    "shopkeeper": (1_500_000, 12_000_000),
    "elderly": (1_500_000, 10_000_000),
    "merchant": (100_000_000, 500_000_000),
}

# Diurnal UPI hour-of-day weights (00:00..23:00), summing to 1.0
_RAW_HOUR_WEIGHTS = np.array(
    [
        0.008,
        0.005,
        0.004,
        0.004,
        0.005,
        0.009,  # 00-05 (quiet night)
        0.018,
        0.032,
        0.048,
        0.062,
        0.068,
        0.066,  # 06-11 (morning commute/work)
        0.064,
        0.058,
        0.054,
        0.052,
        0.056,
        0.064,  # 12-17 (afternoon)
        0.074,
        0.082,
        0.078,
        0.054,
        0.025,
        0.010,  # 18-23 (evening peak)
    ],
    dtype=np.float64,
)
HOUR_WEIGHTS = _RAW_HOUR_WEIGHTS / _RAW_HOUR_WEIGHTS.sum()

# Per-persona relative outgoing payment rate multiplier and amount range (paise)
PERSONA_TXN_RATE: dict[str, float] = {
    "student": 1.15,
    "salaried": 1.10,
    "shopkeeper": 0.90,
    "elderly": 0.55,
    "merchant": 0.15,
}
PERSONA_SPEND_PAISE: dict[str, tuple[int, int]] = {
    "student": (2_000, 60_000),  # ₹20-₹600 (canteen, recharges, friends)
    "salaried": (15_000, 800_000),  # ₹150-₹8,000 (groceries, bills, rent/EMIs)
    "shopkeeper": (10_000, 500_000),
    "elderly": (10_000, 300_000),  # ₹100-₹3,000 (bills, medicine)
    "merchant": (50_000, 500_000),
}


@dataclass
class Population:
    """In-memory account arrays, family links, and recurring contact circles."""

    account_ids: list[str]
    bank_ids: np.ndarray
    personas: np.ndarray
    opened_at_us: np.ndarray
    initial_balances: np.ndarray
    banks: tuple[str, ...]
    cash_sink_idx: dict[str, int]
    student_idx: np.ndarray
    salaried_idx: np.ndarray
    shopkeeper_idx: np.ndarray
    elderly_idx: np.ndarray
    merchant_idx: np.ndarray
    family_parent: dict[int, int]
    salaried_family: dict[int, list[int]]
    salary_payer: dict[int, int]
    pension_payer: dict[int, int]
    p2p_contacts: np.ndarray  # (n_regular, 5) fixed friend/family contacts
    p2m_contacts: np.ndarray  # (n_regular, 4) fixed local shop/merchant contacts
    sender_pool: np.ndarray
    sender_probs: np.ndarray
    p2m_pool: np.ndarray
    p2m_probs: np.ndarray
    n_regular: int


def build_population(
    n_accounts: int,
    n_banks: int,
    days: int,
    start_us: int,
    rng: np.random.Generator,
) -> Population:
    """Create accounts with persona shares, opening dates, balances, and contact circles."""
    banks = active_banks(n_banks)
    n_sinks = len(banks)
    n_reg = n_accounts - n_sinks

    reg_ids = [f"A{i + 1:06d}" for i in range(n_reg)]
    sink_ids = [cash_sink_id(b) for b in banks]
    account_ids = reg_ids + sink_ids

    reg_banks = rng.choice(banks, size=n_reg, replace=True)
    bank_ids = np.concatenate([reg_banks, np.asarray(banks, dtype=object)])

    reg_personas = rng.choice(REGULAR_PERSONAS, size=n_reg, p=PERSONA_WEIGHTS, replace=True)
    personas = np.concatenate([reg_personas, np.full(n_sinks, "cash_sink", dtype=object)])

    # ~10% of regular accounts open mid-simulation; CASH_* sinks open 1-4 years before Day 1
    opened_at_us = np.zeros(n_accounts, dtype=np.int64)
    mid_days = rng.integers(1, max(2, days // 2 + 1), size=n_reg, dtype=np.int64)
    pre_days = rng.integers(1, 730, size=n_reg, dtype=np.int64)
    is_mid = rng.random(n_reg) < 0.10
    opened_at_us[:n_reg] = np.where(
        is_mid, start_us + mid_days * DAY_US, start_us - pre_days * DAY_US
    )
    sink_age_days = rng.integers(365, 1460, size=n_sinks, dtype=np.int64)
    opened_at_us[n_reg:] = start_us - sink_age_days * DAY_US

    # ~10% of regular non-merchant accounts start with low paycheck-to-paycheck balances
    # (₹0-₹1,000) so low initial balance does not single out mules (#153).
    initial_balances = np.zeros(n_accounts, dtype=np.int64)
    low_bal_mask = (reg_personas != "merchant") & (rng.random(n_reg) < 0.10)
    for i in range(n_reg):
        if low_bal_mask[i]:
            initial_balances[i] = int(rng.integers(0, 11)) * 10_000
        else:
            lo, hi = BALANCE_RANGE_PAISE[str(reg_personas[i])]
            initial_balances[i] = int(rng.integers(lo // 100, hi // 100 + 1)) * 100

    cash_sink_idx = {b: n_reg + idx for idx, b in enumerate(banks)}
    student_idx = np.flatnonzero(reg_personas == "student")
    salaried_idx = np.flatnonzero(reg_personas == "salaried")
    shopkeeper_idx = np.flatnonzero(reg_personas == "shopkeeper")
    elderly_idx = np.flatnonzero(reg_personas == "elderly")
    merchant_idx = np.flatnonzero(reg_personas == "merchant")

    # Family links
    adults = np.concatenate([salaried_idx, elderly_idx])
    family_parent: dict[int, int] = {}
    if len(adults) > 0 and len(student_idx) > 0:
        chosen = rng.choice(adults, size=len(student_idx), replace=True)
        for s_idx, p_idx in zip(student_idx, chosen, strict=True):
            family_parent[int(s_idx)] = int(p_idx)

    salaried_family: dict[int, list[int]] = {}
    fam_pool = np.concatenate([student_idx, elderly_idx])
    if len(fam_pool) > 0:
        for sal in salaried_idx:
            k = int(rng.integers(1, 3))
            members = rng.choice(fam_pool, size=min(k, len(fam_pool)), replace=False)
            salaried_family[int(sal)] = [int(m) for m in members]

    # Fixed payroll/pension payers opened before Day 1, spread evenly so none run dry
    pre_opened = opened_at_us[:n_reg] < start_us
    payroll_candidates = merchant_idx[pre_opened[merchant_idx]]
    if len(payroll_candidates) == 0:
        payroll_candidates = merchant_idx
    if len(payroll_candidates) == 0:
        payroll_candidates = shopkeeper_idx[pre_opened[shopkeeper_idx]]
    if len(payroll_candidates) == 0:
        payroll_candidates = np.flatnonzero(pre_opened)
    if len(payroll_candidates) == 0:
        payroll_candidates = np.arange(n_reg, dtype=np.int64)

    salary_payer: dict[int, int] = {}
    if len(salaried_idx) > 0:
        perm = rng.permutation(payroll_candidates)
        for i, sal in enumerate(salaried_idx):
            salary_payer[int(sal)] = int(perm[i % len(perm)])

    pension_payer: dict[int, int] = {}
    if len(elderly_idx) > 0:
        perm = rng.permutation(payroll_candidates)
        for i, eld in enumerate(elderly_idx):
            pension_payer[int(eld)] = int(perm[i % len(perm)])

    # Small clustered P2P contact circle (5 contacts/person, seeded with family)
    offsets = rng.integers(1, min(16, max(2, n_reg)), size=(n_reg, 5), dtype=np.int64)
    signs = rng.choice(np.array([-1, 1], dtype=np.int64), size=(n_reg, 5), replace=True)
    p2p_contacts = (np.arange(n_reg, dtype=np.int64)[:, None] + offsets * signs) % n_reg
    for s_idx, p_idx in family_parent.items():
        p2p_contacts[s_idx, 0] = p_idx
    for sal_idx, members in salaried_family.items():
        for j, m_idx in enumerate(members[:5]):
            p2p_contacts[sal_idx, j] = m_idx

    # P2M pool favors shopkeepers (30-150 customer payments/day) and merchants
    if len(shopkeeper_idx) > 0 or len(merchant_idx) > 0:
        p2m_pool = np.concatenate([shopkeeper_idx, merchant_idx])
        p2m_w = np.concatenate([np.full(len(shopkeeper_idx), 3.0), np.full(len(merchant_idx), 1.0)])
        p2m_probs = p2m_w / p2m_w.sum()
    else:
        p2m_pool = np.arange(n_reg, dtype=np.int64)
        p2m_probs = np.full(n_reg, 1.0 / n_reg)
    p2m_contacts = rng.choice(p2m_pool, size=(n_reg, 4), p=p2m_probs, replace=True)

    sender_pool = np.arange(n_reg, dtype=np.int64)
    raw_rates = np.array([PERSONA_TXN_RATE[str(p)] for p in reg_personas], dtype=np.float64)
    sender_probs = raw_rates / raw_rates.sum()

    return Population(
        account_ids=account_ids,
        bank_ids=bank_ids,
        personas=personas,
        opened_at_us=opened_at_us,
        initial_balances=initial_balances,
        banks=banks,
        cash_sink_idx=cash_sink_idx,
        student_idx=student_idx,
        salaried_idx=salaried_idx,
        shopkeeper_idx=shopkeeper_idx,
        elderly_idx=elderly_idx,
        merchant_idx=merchant_idx,
        family_parent=family_parent,
        salaried_family=salaried_family,
        salary_payer=salary_payer,
        pension_payer=pension_payer,
        p2p_contacts=p2p_contacts,
        p2m_contacts=p2m_contacts,
        sender_pool=sender_pool,
        sender_probs=sender_probs,
        p2m_pool=p2m_pool,
        p2m_probs=p2m_probs,
        n_regular=n_reg,
    )


def scheduled_habit_events_for_hour(
    day: int,
    hour: int,
    h_start_us: int,
    pop: Population,
    rng: np.random.Generator,
) -> list[tuple[int, int, int, int, str]]:
    """Return sorted (ts_us, src, dst, amt_paise, channel) for persona-specific habits.

    Salaries and pensions arrive with random minute/second offsets across 09:00-11:59.
    """
    events: list[tuple[int, int, int, int, str]] = []
    payers = pop.merchant_idx if len(pop.merchant_idx) > 0 else pop.shopkeeper_idx

    def rand_ts() -> int:
        return h_start_us + int(rng.integers(1, 3600)) * 1_000_000

    # Salary (day 1, 31) and pension (day 1, 31) spread over hours 9, 10, 11
    if day in (1, 31) and hour in (9, 10, 11):
        for sal in pop.salaried_idx:
            if int(sal) % 3 == (hour - 9):
                src = pop.salary_payer[int(sal)]
                amt = int(rng.integers(25_000, 120_001)) * 100
                events.append((rand_ts(), src, int(sal), amt, "SALARY"))
        for eld in pop.elderly_idx:
            if int(eld) % 3 == (hour - 9):
                src = pop.pension_payer[int(eld)]
                amt = int(rng.integers(10_000, 40_001)) * 100
                events.append((rand_ts(), src, int(eld), amt, "PENSION"))

    # Pocket money & family transfers (days 2, 32 across hours 10..19)
    if day in (2, 32) and 10 <= hour <= 19:
        slot = hour - 10
        for s_idx, p_idx in pop.family_parent.items():
            if s_idx % 10 == slot:
                amt = int(rng.integers(2_000, 8_001)) * 100
                events.append((rand_ts(), p_idx, s_idx, amt, "P2P"))
        for sal_idx, members in pop.salaried_family.items():
            if sal_idx % 10 == slot:
                for m_idx in members:
                    amt = int(rng.integers(2_000, 10_001)) * 100
                    events.append((rand_ts(), sal_idx, m_idx, amt, "P2P"))

    # Weekly shopkeeper supplier payouts (Wed)
    if day % 7 == 3 and 14 <= hour <= 17 and len(payers) > 0:
        slot = hour - 14
        for shop in pop.shopkeeper_idx:
            if int(shop) % 4 == slot:
                dst = int(rng.choice(payers))
                amt = int(rng.integers(5_000, 35_001)) * 100
                events.append((rand_ts(), int(shop), dst, amt, "P2P"))

    events.sort(key=lambda e: e[0])
    return events
