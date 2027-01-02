"""E1: does following the money find more mules than checks on single accounts? (#63)

It compares the hourly scores of all three methods with the answers, on the test days of level 3.
Make the scores first, with python -m mulegraph.score.
"""

from collections.abc import Sequence
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
from sklearn.metrics import average_precision_score

from mulegraph.eval.labels import labels_at
from mulegraph.eval.metrics import caught_within, delays, first_alerts
from mulegraph.eval.split import from_earlier_parts, left_out, new_mules, times
from mulegraph.io import MODELS, SCORES, Meta, read_table
from mulegraph.truth import ACCOUNTS_TRUTH

LEVEL = 3
SEEDS = (42, 43, 44)  # we report the average of these three (decision on #153)
BUDGETS = (5, 10, 20, 50)  # places in the alert queue each day
MAIN_BUDGET = 10  # the one we report (decision on #63)
NUMBERS = ["pr_auc", "caught_24h", "caught_end", "delay_median_h"]


def run(level: int = LEVEL) -> dict:
    """The content of results/e1.json. E2 uses it for the other levels too.

    rows: the average over the seeds for each method, at the main queue size.
    details: the same numbers for each seed and queue size.
    """
    found, runs = [], []
    for seed in SEEDS:
        folder = Path(f"data/sim/level{level}_seed{seed}")
        meta = Meta.read(folder)
        if (meta.level, meta.seed) != (level, seed):
            raise ValueError(f"{folder} holds level {meta.level} seed {meta.seed}")
        found.append(measure(folder, BUDGETS).assign(seed=seed))
        runs.append(pq.read_schema(folder / SCORES.filename).metadata[b"run_id"].decode())
    details = pd.concat(found)[["seed", "budget", "model", *NUMBERS]]
    rows = details[details["budget"] == MAIN_BUDGET].groupby("model", sort=False)[NUMBERS]
    # Without skipping: a method that caught nobody with one seed has no average delay.
    average = rows.mean(skipna=False).reset_index()
    return {
        "exp": "e1",
        "level": level,
        "run_id": ", ".join(runs),
        "budget": MAIN_BUDGET,
        "seeds": list(SEEDS),
        "rows": _records(average),
        "details": _records(details),
    }


def measure(folder: Path, budgets: Sequence[int], part: str = "test") -> pd.DataFrame:
    """The four numbers for each method and queue size, on one dataset.

    pr_auc: over every account that counts, at every hour. It doesn't depend on the queue.
    caught_24h, caught_end: the share of new mules in the queue within 24 hours, and at all.
    delay_median_h: hours from the first scam money to the alert, for the mules that were caught.
    It is empty if there are none.

    The last three are about the same mules, see caught_within().
    """
    n_days = _n_days(Meta.read(folder))
    truth = read_table(folder, ACCOUNTS_TRUTH)
    scores = read_table(folder, SCORES)
    hours = times(part, n_days)
    _check(scores, hours)

    not_counted = left_out(truth, part, n_days)
    dealt_with = from_earlier_parts(truth, part, n_days)
    first_scam_in = new_mules(truth, part, n_days)
    rows = []
    for model in MODELS:
        one = scores[scores["model"] == model]
        pr_auc = _pr_auc(one[~one["account_id"].isin(not_counted)], truth)
        queued = one[~one["account_id"].isin(dealt_with)]
        for budget in budgets:
            alerts = first_alerts(queued, budget)
            within = caught_within(alerts, first_scam_in, hours[-1])
            delay = delays(alerts, first_scam_in, hours[-1])
            median = delay.median() / pd.Timedelta(hours=1)
            rows.append((model, budget, pr_auc, within, delay.notna().mean(), median))
    return pd.DataFrame(rows, columns=["model", "budget", *NUMBERS])


def _n_days(meta: Meta) -> int:
    return (pd.Timestamp(meta.end_ts) - pd.Timestamp(meta.start_ts)).days


def _check(scores: pd.DataFrame, hours: pd.DatetimeIndex) -> None:
    """All methods must have scored the same accounts, at every hour."""
    n_rows = scores["model"].value_counts()
    for model in MODELS:
        if model not in n_rows:
            raise ValueError(f"scores.parquet has no scores of {model}")
        n_hours = len(hours.intersection(scores.loc[scores["model"] == model, "checkpoint_ts"]))
        if n_hours != len(hours):
            raise ValueError(f"{model} was scored at {n_hours} of the {len(hours)} hours")
        if n_rows[model] != n_rows.max():
            raise ValueError(f"{model} has {n_rows[model]} scores, but another has {n_rows.max()}")


def _pr_auc(scores: pd.DataFrame, truth: pd.DataFrame) -> float:
    answers = []
    for ts, now in scores.set_index("account_id").groupby("checkpoint_ts"):
        answers.append(labels_at(truth, now.index, ts).to_frame("label").join(now["score"]))
    all_hours = pd.concat(answers)
    return float(average_precision_score(all_hours["label"], all_hours["score"]))


def _records(table: pd.DataFrame) -> list[dict]:
    """Rows for JSON, which has no NaN."""
    rows = table.round(4).astype(object)
    return rows.where(table.notna(), None).to_dict("records")
