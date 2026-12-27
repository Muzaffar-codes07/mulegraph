"""Victim complaints generated 1-72 hours after scam payments (#108)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from mulegraph.sim.ledger import ScamRecord
from mulegraph.sim.personas import HOUR_US


def build_complaints(
    scam_records: list[ScamRecord],
    account_ids: list[str],
    rng: np.random.Generator,
    *,
    report_prob: float = 0.7,
) -> pd.DataFrame:
    """Report ~70% of scam payments with a log-normal delay clipped to 1-72 hours."""
    if not scam_records:
        return pd.DataFrame(
            {
                "complaint_id": pd.Series(dtype="object"),
                "victim_account": pd.Series(dtype="object"),
                "txn_id": pd.Series(dtype="int64"),
                "amount_paise": pd.Series(dtype="int64"),
                "reported_at": pd.Series(dtype="datetime64[us]"),
            }
        )

    keep = [rec for rec in scam_records if rng.random() < report_prob]
    if not keep:
        keep = [scam_records[0]]

    rows: list[tuple[str, int, int, int]] = []
    min_delay = 1 * HOUR_US
    max_delay = 72 * HOUR_US
    for rec in keep:
        delay_h = float(np.clip(np.exp(rng.normal(np.log(6.0), 0.85)), 1.0, 72.0))
        delay_us = max(min_delay, min(max_delay, int(round(delay_h * 3600)) * 1_000_000))
        rows.append(
            (
                account_ids[rec.victim_idx],
                rec.txn_id,
                rec.amount_paise,
                rec.ts_us + delay_us,
            )
        )

    rows.sort(key=lambda r: (r[3], r[1]))
    return pd.DataFrame(
        {
            "complaint_id": [f"C{i + 1:04d}" for i in range(len(rows))],
            "victim_account": [r[0] for r in rows],
            "txn_id": np.asarray([r[1] for r in rows], dtype=np.int64),
            "amount_paise": np.asarray([r[2] for r in rows], dtype=np.int64),
            "reported_at": pd.to_datetime(
                np.asarray([r[3] for r in rows], dtype=np.int64), unit="us"
            ),
        }
    )
