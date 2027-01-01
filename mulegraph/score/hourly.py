"""Score every account at every hour of the test days, and keep the reasons for the alerts.

It never reads the ground truth: each model gets a Checkpoint without labels.
"""

from collections.abc import Sequence
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from mulegraph.days import DAY_1, day_bounds
from mulegraph.eval.split import split_days
from mulegraph.features import account_features
from mulegraph.features.graph import snapshot
from mulegraph.io import EXPLANATIONS, SCORES, read_dataset, write_table
from mulegraph.models.base import BaseScorer, Checkpoint
from mulegraph.score.reasons import QueueReasons


def write_scores(folder: Path, scorers: Sequence[BaseScorer], run_id: str) -> Path:
    """Write scores.parquet and explanations.parquet into a dataset folder.

    The models see the cash machines (CASH_*), but the files leave them out.
    The scores file also stores run_id. If something fails, both old files stay.
    """
    if not scorers:
        raise ValueError("scoring needs at least one model")
    data = read_dataset(folder)
    start, end = pd.Timestamp(data.meta.start_ts), pd.Timestamp(data.meta.end_ts)
    if start != DAY_1:
        raise ValueError(f"the dataset starts at {start}, but day 1 is {DAY_1}")
    # Looking up a category is much faster than looking up a million account IDs as text.
    payments = data.payments.astype({"src_account": "category", "dst_account": "category"})

    # A full dataset is about 7 million rows per model, so write each hour instead of holding all.
    path = folder / SCORES.filename
    unfinished = path.with_suffix(".tmp")
    reasons = [QueueReasons(scorer) for scorer in scorers]
    schema = SCORES.schema.with_metadata({"run_id": run_id})
    try:
        with pq.ParquetWriter(unfinished, schema) as file:
            for ts in _test_hours((end - start).days):
                cp = Checkpoint(
                    ts,
                    account_features(payments, data.accounts, ts),
                    snapshot(payments, data.accounts, ts),
                )
                for model in reasons:
                    rows = _rows(model.scorer, cp)
                    table = pa.Table.from_pandas(rows, schema=schema, preserve_index=False)
                    file.write_table(table)
                    model.add(cp, rows)
        found = pd.concat([table for model in reasons for table in model.found])
        write_table(found, folder, EXPLANATIONS)
        return unfinished.replace(path)
    finally:
        unfinished.unlink(missing_ok=True)  # only still there if something went wrong


def _test_hours(n_days: int) -> pd.DatetimeIndex:
    """A day includes the midnight at its end, not the one at its start."""
    days = split_days(n_days)["test"]
    start, _ = day_bounds(days[0], n_days)
    _, end = day_bounds(days[-1], n_days)
    return pd.date_range(start, end, freq="h")[1:]


def _rows(scorer: BaseScorer, cp: Checkpoint) -> pd.DataFrame:
    score = scorer.score(cp)
    if not score.index.equals(cp.features.index) or not score.between(0, 1).all():
        raise ValueError(f"{scorer.name} must give every account a score from 0 to 1 at {cp.ts}")
    # Nobody can freeze a cash machine, so it must not take a place in the alert queue (#176).
    score = score[~score.index.str.startswith("CASH_")]
    return pd.DataFrame(
        {
            "model": scorer.name,
            "checkpoint_ts": cp.ts,
            "account_id": score.index,
            "score": score.to_numpy("float32"),
        }
    )
