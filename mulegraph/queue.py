"""The one rule for who is in the daily alert queue, used by the metrics, the API and replay.

`scores` has the columns account_id, checkpoint_ts and score, for one model.
"""

from collections.abc import Set

import pandas as pd

from mulegraph.days import day_bounds, day_of


def queue_at(
    checkpoint: pd.Timestamp,
    scores: pd.DataFrame,
    already_alerted: Set[str],
    closed: Set[str],
    budget: int = 50,
) -> pd.Series:
    """The accounts in the queue at a checkpoint and their best score so far that day, best first.

    already_alerted: from alerted_before().
    closed: accounts marked FROZEN or FALSE before this day began.
    """
    start, _ = day_bounds(day_of(checkpoint))
    today = scores[(scores["checkpoint_ts"] > start) & (scores["checkpoint_ts"] <= checkpoint)]
    if "model" in today and today["model"].nunique() > 1:
        raise ValueError("pass the scores of one model at a time")
    best = today.groupby("account_id")["score"].max()
    best = best[~best.index.isin(already_alerted | closed)]
    # groupby sorted the accounts by ID, and a stable sort keeps that order for equal scores.
    return best.sort_values(ascending=False, kind="stable").head(budget)


def alerted_before(checkpoint: pd.Timestamp, scores: pd.DataFrame, budget: int = 50) -> set[str]:
    """Accounts in the final queue of any day before the checkpoint's day.

    It ignores closed accounts on purpose. Leaving them out would move the next account into
    an old queue, and that account would then be skipped although nobody ever saw it.
    """
    alerted: set[str] = set()
    for day in range(1, day_of(checkpoint)):
        _, end = day_bounds(day)
        alerted |= set(queue_at(end, scores, alerted, set(), budget).index)
    return alerted
