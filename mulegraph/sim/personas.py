"""Account personas, opening balances, family links, and hourly activity curves."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from mulegraph.sim.banks import assign_banks, cash_sink_id, select_banks

DAY_US = 86_400 * 1_000_000
HOUR_US = 3_600 * 1_000_000

# Persona shares from 04 TRD (sum = 1.00)
PERSONA_NAMES = ("student", "salaried", "shopkeeper", "elderly", "merchant")
PERSONA_SHARES = np.array([0.25, 0.35, 0.15, 0.15, 0.10])

# Diurnal UPI-style hour-of-day weight curve (0..23 IST), peaking 10-13 & 18-21.
HOUR_WEIGHTS = np.array(
    [
        0.008,
        0.005,
        0.004,
        0.004,
        0.006,
        0.014,  # 00-05
        0.028,
        0.042,
        0.055,
        0.068,
        0.075,
        0.072,  # 06-11
        0.068,
        0.062,
        0.056,
        0.054,
        0.058,
        0.068,  # 12-17
        0.078,
        0.076,
        0.062,
        0.042,
        0.026,
        0.015,  # 18-23
    ],
    dtype=np.float64,
)
HOUR_WEIGHTS = HOUR_WEIGHTS / HOUR_WEIGHTS.sum()

# Initial balances (in paise) per persona: (low, high)
INIT_BALANCE_RANGE: dict[str, tuple[int, int]] = {
    "student": (300_000, 1_500_000),  # ₹3,000 - ₹15,000
    "salaried": (2_500_000, 15_000_000),  # ₹25,000 - ₹1,50,000
    "shopkeeper": (3_000_000, 20_000_000),  # ₹30,000 - ₹2,00,000
    "elderly": (5_000_000, 40_000_000),  # ₹50,000 - ₹4,00,000
    "merchant": (5_000_000, 30_000_000),  # ₹50,000 - ₹3,00,000
}


@dataclass
class Population:
    """In-memory account arrays for fast simulation."""

    account_ids: list[str]
    bank_ids: np.ndarray  # str array len N
    personas: np.ndarray  # str array len N
    opened_at_us: np.ndarray  # int64 array len N
    initial_balances: np.ndarray  # int64 array len N
    banks: tuple[str, ...]
    cash_sink_idx: dict[str, int]
    student_idx: np.ndarray
    salaried_idx: np.ndarray
    shopkeeper_idx: np.ndarray
    elderly_idx: np.ndarray
    merchant_idx: np.ndarray
    family_parent: dict[int, int]  # student -> salaried/elderly parent
    salaried_family: dict[int, list[int]]  # salaried -> family recipients
    p2p_contacts: np.ndarray  # shape (n_regular, 6) recurring family/friend P2P contacts
    n_regular: int


def build_population(
    n_accounts: int,
    n_banks: int,
    start_us: int,
    rng: np.random.Generator,
) -> Population:
    """Generate regular accounts + per-bank cash sink accounts."""
    banks = select_banks(n_banks)
    n_regular = n_accounts - len(banks)
    if n_regular < 20:
        raise ValueError("n_accounts must be large enough for regular accounts plus cash sinks")

    account_ids = [f"A{i:06d}" for i in range(1, n_regular + 1)]
    reg_banks = assign_banks(n_regular, banks, rng)

    # Exact-ratio persona assignment shuffled deterministically
    counts = np.floor(PERSONA_SHARES * n_regular).astype(int)
    counts[1] += n_regular - int(counts.sum())  # put rounding remainder in salaried
    reg_personas = np.empty(n_regular, dtype=object)
    pos = 0
    for name, cnt in zip(PERSONA_NAMES, counts, strict=True):
        reg_personas[pos : pos + cnt] = name
        pos += cnt
    rng.shuffle(reg_personas)

    # Opening dates: 10..1200 days before simulation start (mules will be adjusted per level)
    ages_days = rng.integers(10, 1200, size=n_regular, dtype=np.int64)
    reg_opened = start_us - ages_days * DAY_US

    reg_balances = np.zeros(n_regular, dtype=np.int64)
    for name, (lo, hi) in INIT_BALANCE_RANGE.items():
        mask = reg_personas == name
        n_m = int(mask.sum())
        if n_m:
            # Round initial balances to nearest ₹100
            reg_balances[mask] = rng.integers(lo // 10_000, hi // 10_000 + 1, size=n_m) * 10_000

    # Append cash sinks: CASH_A, CASH_B, ...
    sink_ids = [cash_sink_id(b) for b in banks]
    sink_banks = np.asarray(banks, dtype=object)
    sink_personas = np.full(len(banks), "cash_sink", dtype=object)
    sink_opened = np.full(len(banks), start_us - 1825 * DAY_US, dtype=np.int64)
    sink_balances = np.zeros(len(banks), dtype=np.int64)

    cash_sink_idx = {b: n_regular + i for i, b in enumerate(banks)}

    all_ids = account_ids + sink_ids
    all_banks = np.concatenate([reg_banks, sink_banks])
    all_personas = np.concatenate([reg_personas, sink_personas])
    all_opened = np.concatenate([reg_opened, sink_opened])
    all_balances = np.concatenate([reg_balances, sink_balances])

    student_idx = np.flatnonzero(reg_personas == "student")
    salaried_idx = np.flatnonzero(reg_personas == "salaried")
    shopkeeper_idx = np.flatnonzero(reg_personas == "shopkeeper")
    elderly_idx = np.flatnonzero(reg_personas == "elderly")
    merchant_idx = np.flatnonzero(reg_personas == "merchant")

    # Family links
    adults = np.concatenate([salaried_idx, elderly_idx])
    family_parent: dict[int, int] = {}
    if len(adults) > 0:
        chosen_parents = rng.choice(adults, size=len(student_idx), replace=True)
        for s_idx, p_idx in zip(student_idx, chosen_parents, strict=True):
            family_parent[int(s_idx)] = int(p_idx)

    salaried_family: dict[int, list[int]] = {}
    pool = np.concatenate([student_idx, elderly_idx])
    if len(pool) > 0:
        for sal in salaried_idx:
            k = int(rng.integers(1, 3))
            members = rng.choice(pool, size=min(k, len(pool)), replace=False)
            salaried_family[int(sal)] = [int(m) for m in members]

    # Fixed recurring P2P contact circle (6 contacts per regular account, seeded with family)
    n_contacts = 6
    p2p_contacts = rng.integers(0, max(1, n_regular), size=(n_regular, n_contacts), dtype=np.int64)
    for s_idx, p_idx in family_parent.items():
        p2p_contacts[s_idx, 0] = p_idx
    for sal_idx, members in salaried_family.items():
        for j, m_idx in enumerate(members[:n_contacts]):
            p2p_contacts[sal_idx, j] = m_idx

    return Population(
        account_ids=all_ids,
        bank_ids=all_banks,
        personas=all_personas,
        opened_at_us=all_opened,
        initial_balances=all_balances,
        banks=banks,
        cash_sink_idx=cash_sink_idx,
        student_idx=student_idx,
        salaried_idx=salaried_idx,
        shopkeeper_idx=shopkeeper_idx,
        elderly_idx=elderly_idx,
        merchant_idx=merchant_idx,
        family_parent=family_parent,
        salaried_family=salaried_family,
        p2p_contacts=p2p_contacts,
        n_regular=n_regular,
    )
