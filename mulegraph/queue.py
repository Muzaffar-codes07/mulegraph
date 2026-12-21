"""The alert queue rule: the one implementation used by metrics, the API and replay (04 TRD).

At every hourly checkpoint, the day's queue holds the top `budget` accounts by their highest
score so far that day. Accounts already in an earlier day's final queue, or marked FROZEN or
FALSE, are skipped, so their slots go to new accounts. A day runs from just after midnight up
to and including the next midnight: the 00:00 checkpoint closes the previous day's queue.
"""

from collections.abc import Iterable

import pandas as pd

DAY = pd.Timedelta(days=1)
COLUMNS = ("account_id", "checkpoint_ts", "score")


def day_start(checkpoint: pd.Timestamp) -> pd.Timestamp:
    """The midnight that opens the day `checkpoint` belongs to."""
    return pd.Timestamp(checkpoint).ceil("D") - DAY


def queue_at(
    checkpoint: pd.Timestamp,
    scores: pd.DataFrame,
    already_alerted: Iterable[str],
    closed: Iterable[str],
    budget: int = 50,
) -> pd.Series:
    """The day's running queue at `checkpoint`.

    `scores` holds one model's scores, with the columns of scores.parquet: account_id,
    checkpoint_ts and score. Returns the queued accounts' best score today, highest
    first, indexed by account_id. Ties go to the lower account_id.
    """
    missing = [c for c in COLUMNS if c not in scores.columns]
    if missing:
        raise KeyError(f"scores is missing columns: {missing}")

    checkpoint = pd.Timestamp(checkpoint)
    start = day_start(checkpoint)
    ts = scores["checkpoint_ts"]
    today = scores[(ts > start) & (ts <= checkpoint)]
    best = today.groupby("account_id")["score"].max()
    best = best.drop(labels=set(already_alerted) | set(closed), errors="ignore")
    ranked = best.reset_index().sort_values(["score", "account_id"], ascending=[False, True])
    queue = ranked.head(budget).set_index("account_id")["score"]
    queue.name = "score"
    return queue


def alerted_before(
    checkpoint: pd.Timestamp,
    scores: pd.DataFrame,
    closed: Iterable[str],
    budget: int = 50,
) -> set[str]:
    """Accounts in the final queue of any day before the one `checkpoint` belongs to.

    Each day's final queue depends on the days before it, so they are rebuilt in order.
    Pass the result as `already_alerted` to `queue_at`.
    """
    closed = set(closed)
    current = day_start(checkpoint)
    ts = scores["checkpoint_ts"]
    if scores.empty or ts.min() > current:
        return set()

    alerted: set[str] = set()
    day = day_start(ts.min())
    while day < current:
        end_of_day = day + DAY
        alerted |= set(queue_at(end_of_day, scores, alerted, closed, budget).index)
        day = end_of_day
    return alerted
