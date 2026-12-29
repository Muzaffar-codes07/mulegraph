"""Which mules the alert queue catches, and how soon.

`scores` has the columns account_id, checkpoint_ts and score, for one model.
"""

import pandas as pd

from mulegraph.queue import queue_at

DAY = pd.Timedelta(days=1)


def first_alerts(scores: pd.DataFrame, budget: int = 50) -> pd.Series:
    """The first checkpoint at which each account was in the queue, indexed by account_id."""
    first: dict[str, pd.Timestamp] = {}
    alerted: set[str] = set()  # in the final queue of an earlier day, as in alerted_before()
    for _, today in scores.groupby(scores["checkpoint_ts"].dt.ceil("D")):
        hours = sorted(today["checkpoint_ts"].unique())
        # Leave out rows that can't change the queue, which is much faster: accounts that are
        # skipped today, and scores that `budget` others beat at the same hour.
        today = today[~today["account_id"].isin(alerted)]
        place = today.groupby("checkpoint_ts")["score"].rank(method="min", ascending=False)
        today = today[place <= budget]
        for ts in hours:
            queue = queue_at(ts, today, alerted, set(), budget).index
            for account in queue:
                first.setdefault(account, ts)
        alerted |= set(queue)
    return pd.Series(first, dtype="datetime64[us]")


def caught_within(
    alerts: pd.Series, first_scam_in: pd.Series, end: pd.Timestamp, limit: pd.Timedelta = DAY
) -> float:
    """The share of mules that were in the queue within the limit of their first scam money.

    alerts: from first_alerts().
    first_scam_in: when each mule got its first scam money, indexed by account_id.
    end: the last checkpoint. A mule with less time than the limit before it isn't counted.

    A mule alerted before its first scam money isn't counted either: it had done nothing
    wrong yet, so the alert was neither right nor wrong (#38). The result is empty when no
    mule counts.
    """
    return float((delays(alerts, first_scam_in, end, limit) <= limit).mean())


def delays(
    alerts: pd.Series, first_scam_in: pd.Series, end: pd.Timestamp, limit: pd.Timedelta = DAY
) -> pd.Series:
    """Time from the first scam money to the alert, for each mule that caught_within() counts.

    It is empty for a mule that was never in the queue.
    """
    delay = alerts.reindex(first_scam_in.index) - first_scam_in
    return delay[(first_scam_in + limit <= end) & ~(delay < pd.Timedelta(0))]
