"""E3: does the trace find where the stolen money really is? (#75)

It traces every complaint of the test days with both rules, and compares the result with the
simulator's ledger at the moment of the report.

The ledger follows the money of a scam case. If a victim paid more than once in one case, it can't
tell those payments apart, so a trace is right about a rupee if the money of that case is there.
"""

import time
from pathlib import Path

import numpy as np
import pandas as pd

from mulegraph.days import day_bounds
from mulegraph.eval.e1 import _records
from mulegraph.eval.split import split_days
from mulegraph.io import Dataset, Meta, read_dataset, read_table
from mulegraph.trace import Complaint, TraceResult, trace
from mulegraph.trace.fifo import RULES
from mulegraph.truth import PAYMENTS_TRUTH, TAINT_LEDGER

LEVEL = 3
SEEDS = (42, 43, 44)
# How to combine the seeds: the slowest trace is the slowest of them all.
NUMBERS = {
    "complaints": "mean",
    "stolen_paise": "mean",
    "accuracy": "mean",
    "accuracy_one_payment": "mean",
    "recoverable_paise": "mean",
    "recoverable_right": "mean",
    "ms_median": "mean",
    "ms_max": "max",
}


def run() -> dict:
    """The content of results/e3.json.

    rows: the average over the seeds for each rule.
    details: the same numbers for each seed.
    """
    found = []
    for seed in SEEDS:
        folder = Path(f"data/sim/level{LEVEL}_seed{seed}")
        meta = Meta.read(folder)
        if (meta.level, meta.seed) != (LEVEL, seed):
            raise ValueError(f"{folder} holds level {meta.level} seed {meta.seed}")
        found.append(measure(folder).assign(seed=seed))
    details = pd.concat(found)[["seed", "rule", *NUMBERS]]
    rows = details.groupby("rule", sort=False).agg(NUMBERS).reset_index()
    return {
        "exp": "e3",
        "level": LEVEL,
        "seeds": list(SEEDS),
        "rows": _records(rows),
        "details": _records(details),
    }


def measure(folder: Path, part: str = "test") -> pd.DataFrame:
    """One row for each rule, over all complaints reported on the days of this part.

    accuracy: the share of the stolen money that the trace puts where it really is. That is an
    account, or gone as cash or at a shop.
    accuracy_one_payment: the same, only for cases in which the victim paid once.
    recoverable_paise: what the freeze lists say can still be saved.
    recoverable_right: the share of that which really is money of the reported case.
    ms_median, ms_max: how long one trace takes, with the payments already in memory.
    """
    data = read_dataset(folder)
    ledger = read_table(folder, TAINT_LEDGER)
    complaints = _complaints(data, read_table(folder, PAYMENTS_TRUTH), part)
    return compare(data, ledger, complaints)


def compare(data: Dataset, ledger: pd.DataFrame, complaints: pd.DataFrame) -> pd.DataFrame:
    """The rows of measure(), for these complaints."""
    came_from_victim = ~ledger["txn_id"].isin(ledger.loc[ledger["amount_out_paise"] > 0, "txn_id"])
    n_payments = ledger[came_from_victim].groupby("scam_case_id").size()

    traces = []
    for c in complaints.itertuples():
        known = (ledger["scam_case_id"] == c.scam_case_id) & (ledger["ts"] <= c.reported_at)
        held, gone = _answer(ledger[known])
        complaint = Complaint(c.dst_account, c.ts, c.amount_paise, c.reported_at)
        balances = _balances(data, c.reported_at)
        for rule in RULES:
            start = time.perf_counter()
            result = trace(complaint, data.payments, balances, rule)
            ms = (time.perf_counter() - start) * 1000
            one = n_payments[c.scam_case_id] == 1
            traces.append((rule, one, c.amount_paise, *_compare(result, held, gone), ms))
    columns = ["rule", "one_payment", "stolen", "found", "recoverable", "right", "ms"]
    table = pd.DataFrame(traces, columns=columns)
    rows = [(rule, *_numbers(one)) for rule, one in table.groupby("rule", sort=False)]
    return pd.DataFrame(rows, columns=["rule", *NUMBERS])


def _complaints(data: Dataset, payments_truth: pd.DataFrame, part: str) -> pd.DataFrame:
    """The complaints reported on the days of this part, with their payment and scam case."""
    start, end = _bounds(data, part)
    reported = data.complaints["reported_at"]
    complaints = data.complaints[(reported >= start) & (reported < end)]
    if complaints.empty:
        raise ValueError(f"no complaints in the {part} days")
    paid = data.payments[["txn_id", "ts", "dst_account"]]
    return complaints.merge(paid, on="txn_id").merge(payments_truth, on="txn_id")


def _bounds(data: Dataset, part: str) -> tuple[pd.Timestamp, pd.Timestamp]:
    """When the first day of this part starts, and when the last one ends."""
    n_days = (pd.Timestamp(data.meta.end_ts) - pd.Timestamp(data.meta.start_ts)).days
    days = split_days(n_days)[part]
    return day_bounds(days[0], n_days)[0], day_bounds(days[-1], n_days)[1]


def _answer(ledger: pd.DataFrame) -> tuple[pd.Series, int]:
    """Where the money of one case really is: paise in each account, and paise that are gone."""
    amounts = ledger.groupby("account_id")[["amount_in_paise", "amount_out_paise"]].sum()
    held = amounts["amount_in_paise"] - amounts["amount_out_paise"]
    # Cash and shops have no row of their own, so nobody received these payments.
    received = ledger.loc[ledger["amount_in_paise"] > 0, "txn_id"]
    gone = ledger.loc[~ledger["txn_id"].isin(received), "amount_out_paise"].sum()
    return held, int(gone)


def _balances(data: Dataset, ts: pd.Timestamp) -> pd.Series:
    """Paise in each account at this moment."""
    past = data.payments[data.payments["ts"] <= ts]
    came_in = past.groupby("dst_account")["amount_paise"].sum()
    went_out = past.groupby("src_account")["amount_paise"].sum()
    initial = data.accounts.set_index("account_id")["initial_balance_paise"]
    return initial.add(came_in, fill_value=0).sub(went_out, fill_value=0).astype("int64")


def _compare(result: TraceResult, held: pd.Series, gone: int) -> tuple[int, int, int]:
    """Paise found in the right place, recoverable paise, and how many of those are right."""
    freeze = result.freeze_list.set_index("account_id")
    really = held.reindex(freeze.index, fill_value=0)
    found = np.minimum(freeze["tainted_held"], really).sum() + min(result.lost_to_cashout, gone)
    right = np.minimum(freeze["recoverable"], really).sum()
    return int(found), int(freeze["recoverable"].sum()), int(right)


def _numbers(traces: pd.DataFrame) -> tuple:
    """In the order of NUMBERS."""
    one = traces[traces["one_payment"]]
    stolen, recoverable = traces["stolen"].sum(), traces["recoverable"].sum()
    return (
        len(traces),
        stolen,
        traces["found"].sum() / stolen,
        one["found"].sum() / one["stolen"].sum() if len(one) else np.nan,
        recoverable,
        traces["right"].sum() / recoverable if recoverable else np.nan,
        traces["ms"].median(),
        traces["ms"].max(),
    )
