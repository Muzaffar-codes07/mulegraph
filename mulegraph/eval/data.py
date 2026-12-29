"""A simulated dataset with its answers, cut into the parts for training and testing.

Models get the answers from here, as Checkpoint.labels. They never read the ground truth.
"""

from pathlib import Path

import pandas as pd
from sklearn.metrics import average_precision_score

from mulegraph.days import DAY_1, day_bounds
from mulegraph.eval.labels import MULE_ROLES, labels_at
from mulegraph.eval.metrics import caught_within, first_alerts
from mulegraph.eval.split import from_earlier_parts, left_out, split_days
from mulegraph.features import account_features
from mulegraph.features.graph import snapshot
from mulegraph.io import read_dataset, read_table
from mulegraph.models.base import BaseScorer, Checkpoint
from mulegraph.truth import ACCOUNTS_TRUTH


class LabelledData:
    def __init__(self, folder: Path):
        data = read_dataset(folder)
        self.meta = data.meta
        start, end = pd.Timestamp(data.meta.start_ts), pd.Timestamp(data.meta.end_ts)
        if start != DAY_1:
            raise ValueError(f"the dataset starts at {start}, but day 1 is {DAY_1}")
        self.n_days = (end - start).days
        self.accounts = data.accounts
        # Looking up a category is much faster than looking up a million account IDs as text.
        self.payments = data.payments.astype({"src_account": "category", "dst_account": "category"})
        self._truth = read_table(folder, ACCOUNTS_TRUTH)

    def training(self, part: str) -> list[Checkpoint]:
        """The checkpoints of "train" or "validation" with labels, one every 6 hours."""
        if part == "test":
            raise ValueError("a model must never be trained or tuned on the test days")
        found = []
        for ts in self._times(part, "6h"):
            cp = self.checkpoint(ts)
            found.append(Checkpoint(ts, cp.features, cp.graph, self._labels(part, cp)))
        return found

    def checkpoint(self, ts: pd.Timestamp) -> Checkpoint:
        """What a model may see at one time. It has no labels."""
        return Checkpoint(
            ts,
            account_features(self.payments, self.accounts, ts),
            snapshot(self.payments, self.accounts, ts),
        )

    def evaluate(self, scorer: BaseScorer, part: str, budget: int = 50) -> dict[str, float]:
        """Score every hour of a part and compare with the answers.

        pr_auc: over every account that counts, at every hour.
        mule_share: the share of mules among them, which is the PR-AUC of random scores.
        caught_24h: see caught_within(), for the mules whose first scam money came in this part.

        budget: the places in the alert queue each day. The queue starts empty on the first day of
        the part, so mules of earlier rings would fill it first and a small queue would only
        measure that backlog. They are taken out, as if they had been dealt with before (#165).
        Rings that start later stay in: an alert on one is still a wrong alert.
        """
        scores, labels = [], []
        times = self._times(part, "h")
        for ts in times:
            cp = self.checkpoint(ts)
            score = scorer.score(cp).rename("score")
            scores.append(score.rename_axis("account_id").reset_index().assign(checkpoint_ts=ts))
            labels.append(self._labels(part, cp).to_frame("label").join(score))
        answers = pd.concat(labels)

        mules = self._truth[
            self._truth["role"].isin(MULE_ROLES)
            & ~self._truth["account_id"].isin(self._left_out(part))
            & (self._truth["first_scam_in_at"] > day_bounds(self._days(part)[0], self.n_days)[0])
        ]
        first_scam_in = mules.set_index("account_id")["first_scam_in_at"]
        queued = pd.concat(scores, ignore_index=True)
        dealt_with = from_earlier_parts(self._truth, part, self.n_days)
        alerts = first_alerts(queued[~queued["account_id"].isin(dealt_with)], budget)
        return {
            "pr_auc": float(average_precision_score(answers["label"], answers["score"])),
            "mule_share": float(answers["label"].mean()),
            "caught_24h": caught_within(alerts, first_scam_in, times[-1]),
        }

    def _days(self, part: str) -> range:
        return split_days(self.n_days)[part]

    def _times(self, part: str, every: str) -> pd.DatetimeIndex:
        """A day includes the midnight at its end, not the one at its start."""
        days = self._days(part)
        start, _ = day_bounds(days[0], self.n_days)
        _, end = day_bounds(days[-1], self.n_days)
        return pd.date_range(start, end, freq=every)[1:]

    def _left_out(self, part: str) -> set[str]:
        return left_out(self._truth, part, self.n_days)

    def _labels(self, part: str, cp: Checkpoint) -> pd.Series:
        labels = labels_at(self._truth, cp.features.index, cp.ts)
        return labels[~labels.index.isin(self._left_out(part))]
