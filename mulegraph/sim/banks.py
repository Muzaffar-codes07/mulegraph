"""Fictional banks (Bank A..H) and per-bank ATM cash-out sink accounts."""

from __future__ import annotations

import numpy as np

from mulegraph.io import BANKS


def select_banks(n_banks: int) -> tuple[str, ...]:
    """Return the active fictional bank IDs."""
    if not 1 <= n_banks <= len(BANKS):
        raise ValueError(f"n_banks must be between 1 and {len(BANKS)}")
    return BANKS[:n_banks]


def cash_sink_id(bank_id: str) -> str:
    """Return the ATM cash-out sink account ID for a bank."""
    return f"CASH_{bank_id}"


def assign_banks(n_regular: int, banks: tuple[str, ...], rng: np.random.Generator) -> np.ndarray:
    """Assign each regular account to one of the active banks with realistic skew."""
    if len(banks) == 1:
        return np.full(n_regular, banks[0], dtype=object)
    # Slightly uneven bank market shares (Dirichlet-like fixed weights normalized to n_banks)
    raw = np.linspace(1.5, 0.7, num=len(banks))
    probs = raw / raw.sum()
    idx = rng.choice(len(banks), size=n_regular, p=probs)
    bank_arr = np.asarray(banks, dtype=object)
    return bank_arr[idx]
