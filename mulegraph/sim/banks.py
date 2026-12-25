"""Fictional banks A-H and per-bank ATM cash-out sink IDs."""

from __future__ import annotations

from mulegraph.io import BANKS


def active_banks(n_banks: int) -> tuple[str, ...]:
    """Return the first n_banks bank codes ('A'..'H')."""
    if not 1 <= n_banks <= len(BANKS):
        raise ValueError(f"n_banks must be 1..{len(BANKS)}, got {n_banks}")
    return BANKS[:n_banks]


def cash_sink_id(bank_id: str) -> str:
    """Return the canonical ATM cash-out sink account ID for a bank."""
    return f"CASH_{bank_id}"
