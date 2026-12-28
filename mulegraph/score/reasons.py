"""Why an account was flagged: the five factors that moved its score the most (#48).

An account's place in the daily queue comes from its best score so far that day. So the reasons
explain the hour of that score. To show the reasons at any time, take the account's newest ones
up to that time.
"""

import json

import pandas as pd
import xgboost

from mulegraph.io import EXPLANATIONS, FEATURE_COLUMNS
from mulegraph.models.base import BaseScorer, Checkpoint
from mulegraph.models.hybrid import MuleGraphScorer
from mulegraph.models.rules import RulesScorer
from mulegraph.queue import queue_at

NETWORK_PATTERN = "network_pattern"  # all graph numbers together
N_FACTORS = 5
# Twice the daily queue: when investigators close accounts, the next ones move into it.
N_ACCOUNTS = 100
# The feature that says the most about each rule. The reasons use its sentence.
RULE_FEATURES = {
    "R1": "pass_through_24h",
    "R2": "new_senders_24h",
    "R3": "dormant_days_before",
    "R4": "fan_out_7d",
}


class QueueReasons:
    """Collects one model's reasons, hour by hour, for the accounts in its daily queue."""

    def __init__(self, scorer: BaseScorer):
        self.scorer = scorer
        self.found: list[pd.DataFrame] = []
        self._best: pd.DataFrame | None = None  # each account's best score so far today
        self._alerted: set[str] = set()  # as in alerted_before()

    def add(self, cp: Checkpoint, scores: pd.DataFrame) -> None:
        """Take the scores of the next hour, and explain those that are new in the queue."""
        # A stable sort keeps the earlier hour when an account has the same score again.
        best = (
            pd.concat([self._best, scores])
            .sort_values("score", ascending=False, kind="stable")
            .drop_duplicates("account_id")
        )
        queue = queue_at(cp.ts, best, self._alerted, set(), N_ACCOUNTS)
        now = best.loc[best["checkpoint_ts"] == cp.ts, "account_id"]
        new = queue[queue.index.isin(now)]
        if len(new):
            self.found.append(explain(self.scorer, cp, new))
        self._best = best
        if cp.ts == cp.ts.normalize():  # midnight closes the day
            self._alerted |= set(queue_at(cp.ts, best, self._alerted, set()).index)
            self._best = None


def explain(scorer: BaseScorer, cp: Checkpoint, scores: pd.Series) -> pd.DataFrame:
    """Rows for explanations.parquet, one for each account in scores."""
    rows = []
    for account, moved in contributions(scorer, cp, scores).iterrows():
        values = {**cp.features.loc[account], NETWORK_PATTERN: 0.0}  # that one has no value
        # The file needs a number, so a factor whose value is empty is left out.
        moved = moved[[moved[name] != 0 and pd.notna(values[name]) for name in moved.index]]
        strongest = moved.abs().sort_values(ascending=False, kind="stable").index[:N_FACTORS]
        factors = [
            {"feature": name, "value": float(values[name]), "shap": float(moved[name])}
            for name in strongest
        ]
        rows.append((scorer.name, cp.ts, account, json.dumps(factors), _text(factors)))
    return pd.DataFrame(rows, columns=EXPLANATIONS.schema.names)


def contributions(scorer: BaseScorer, cp: Checkpoint, scores: pd.Series) -> pd.DataFrame:
    """How much each factor moved the score of each account in scores.

    For XGBoost these are SHAP values, in log-odds. XGBoost computes them itself; SHAP's
    TreeExplainer calls the same function. For the rules they are parts of the score.
    """
    if isinstance(scorer, RulesScorer):
        return _rule_contributions(scorer, cp, scores)
    x = scorer.inputs(cp) if isinstance(scorer, MuleGraphScorer) else cp.features
    x = x.loc[scores.index]
    shap = scorer.xgboost.get_booster().predict(xgboost.DMatrix(x), pred_contribs=True)
    # The last column is the starting value, which is the same for every account.
    found = pd.DataFrame(shap[:, :-1], index=x.index, columns=x.columns)
    graph = [name for name in found if name not in FEATURE_COLUMNS]
    if graph:
        found[NETWORK_PATTERN] = found[graph].sum(axis=1)
    return found.drop(columns=graph)


def _rule_contributions(scorer: RulesScorer, cp: Checkpoint, scores: pd.Series) -> pd.DataFrame:
    fired = scorer.rules(cp.features.loc[scores.index])
    found = fired.rename(columns=RULE_FEATURES) / 4
    # An account that breaks no rule only has the tie-break: how much money came in.
    found["in_amt_24h"] = scores.where(~fired.any(axis=1), 0)
    return found


def _text(factors: list[dict]) -> str:
    """The strongest reason for the alert. Factors below 0 speak against it."""
    # Bhanu's render() (#56) will turn this into a sentence.
    top = max(factors, key=lambda factor: factor["shap"])
    return f"{top['feature']}: {top['value']:g}"
