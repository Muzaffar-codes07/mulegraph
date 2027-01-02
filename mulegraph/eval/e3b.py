"""E3b: what does it cost when a victim reports late? (#77)

It repeats E3 as if every victim had reported 1, 6, 24 or 72 hours after the payment. Nobody in the
simulator reacts to a report, so the payments stay the same.
"""

from pathlib import Path

import pandas as pd

from mulegraph.eval import e3
from mulegraph.eval.e1 import _records
from mulegraph.io import Meta, read_dataset, read_table
from mulegraph.truth import PAYMENTS_TRUTH, TAINT_LEDGER

DELAYS = (1, 6, 24, 72)  # hours
NUMBERS = [
    "complaints",
    "stolen_paise",
    "recoverable_paise",
    "recoverable_share",
    "recoverable_right",
    "saved_share",
]


def run() -> dict:
    """The content of results/e3b.json.

    rows: the average over the seeds for each delay and rule.
    details: the same numbers for each seed.
    """
    found = []
    for seed in e3.SEEDS:
        folder = Path(f"data/sim/level{e3.LEVEL}_seed{seed}")
        meta = Meta.read(folder)
        if (meta.level, meta.seed) != (e3.LEVEL, seed):
            raise ValueError(f"{folder} holds level {meta.level} seed {meta.seed}")
        found.append(measure(folder).assign(seed=seed))
    details = pd.concat(found)[["seed", "delay_h", "rule", *NUMBERS]]
    rows = details.groupby(["delay_h", "rule"], sort=False)[NUMBERS].mean(skipna=False)
    return {
        "exp": "e3b",
        "level": e3.LEVEL,
        "seeds": list(e3.SEEDS),
        "rows": _records(rows.reset_index()),
        "details": _records(details),
    }


def measure(folder: Path, part: str = "test") -> pd.DataFrame:
    """One row for each delay and rule, always over the same complaints.

    These are the complaints of E3, without those paid less than 72 hours before the days end. We
    can't know where that money was after 72 hours.

    recoverable_paise: what the freeze lists say can still be saved.
    recoverable_share: the same, as a share of the stolen money.
    recoverable_right: the share of it which really is money of the reported case. It is empty if
    nothing is recoverable.
    saved_share: that money, as a share of the stolen money. This is what reporting early saves.
    """
    data = read_dataset(folder)
    ledger = read_table(folder, TAINT_LEDGER)
    complaints = e3._complaints(data, read_table(folder, PAYMENTS_TRUTH), part)
    _, end = e3._bounds(data, part)
    longest = pd.Timedelta(hours=max(DELAYS))
    complaints = complaints[complaints["ts"] + longest < end]
    if complaints.empty:
        raise ValueError(
            f"no complaints about payments made {max(DELAYS)} hours before the end "
            f"of the {part} days"
        )
    found = []
    for hours in DELAYS:
        reported = complaints.assign(reported_at=complaints["ts"] + pd.Timedelta(hours=hours))
        found.append(e3.compare(data, ledger, reported).assign(delay_h=hours))
    table = pd.concat(found, ignore_index=True)
    table["recoverable_share"] = table["recoverable_paise"] / table["stolen_paise"]
    table["saved_share"] = table["recoverable_share"] * table["recoverable_right"].fillna(0)
    return table[["delay_h", "rule", *NUMBERS]]
