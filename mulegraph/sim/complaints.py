"""Victim complaint generation with realistic reporting delays (1-72 h)."""

from __future__ import annotations

import numpy as np
import pandas as pd

HOUR_US = 3_600 * 1_000_000
MIN_DELAY_H = 1.0
MAX_DELAY_H = 72.0


def generate_complaints(
    scam_payments: list[tuple[int, int, str, int]],
    account_ids: list[str],
    rng: np.random.Generator,
    report_prob: float = 0.7,
    median_delay_h: float = 6.0,
) -> pd.DataFrame:
    """Create complaints for victim->L1 scam payments.

    Each element of scam_payments is (txn_id, ts_us, victim_idx_or_str, amount_paise).
    Wait: victim_account is passed directly as string account_id.
    """
    if not scam_payments:
        return _empty_complaints()

    complaint_ids: list[str] = []
    victims: list[str] = []
    txn_ids: list[int] = []
    amounts: list[int] = []
    reported_us: list[int] = []

    mu = float(np.log(median_delay_h))
    sigma = 0.8
    idx = 1

    draws = rng.random(len(scam_payments))
    delays_h = np.clip(
        rng.lognormal(mean=mu, sigma=sigma, size=len(scam_payments)), MIN_DELAY_H, MAX_DELAY_H
    )

    for i, (txn_id, ts_us, victim_id, amount_paise) in enumerate(scam_payments):
        if draws[i] <= report_prob:
            complaint_ids.append(f"C{idx:04d}")
            victims.append(victim_id)
            txn_ids.append(int(txn_id))
            amounts.append(int(amount_paise))
            reported_us.append(int(ts_us + round(float(delays_h[i]) * HOUR_US)))
            idx += 1

    if not complaint_ids:
        return _empty_complaints()

    return pd.DataFrame(
        {
            "complaint_id": complaint_ids,
            "victim_account": victims,
            "txn_id": pd.Series(txn_ids, dtype="int64"),
            "amount_paise": pd.Series(amounts, dtype="int64"),
            "reported_at": pd.to_datetime(reported_us, unit="us"),
        }
    )


def _empty_complaints() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "complaint_id": pd.Series(dtype="object"),
            "victim_account": pd.Series(dtype="object"),
            "txn_id": pd.Series(dtype="int64"),
            "amount_paise": pd.Series(dtype="int64"),
            "reported_at": pd.Series(dtype="datetime64[us]"),
        }
    )
