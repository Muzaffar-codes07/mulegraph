"""The per-account baseline: MuleGraph's XGBoost on the account features, without the graph."""

from pathlib import Path

import pandas as pd
from xgboost import XGBClassifier

from mulegraph.models.base import Checkpoint
from mulegraph.models.boosting import fit_xgboost


class PerAccountScorer:
    """XGBoost on the 18 account features only.

    It trains on every training checkpoint (days 1 to 24, Decision on #42), with the same
    settings as MuleGraph's XGBoost. The gap between the two is the value of the graph.
    Labels come from `Checkpoint.labels`; this module never reads the ground truth.
    """

    name = "per_account"
    xgboost: XGBClassifier

    def fit(self, train: list[Checkpoint], val: list[Checkpoint]) -> None:
        if not train:
            raise ValueError("the per-account baseline needs training checkpoints")
        self.xgboost = fit_xgboost(*_labelled(train), *_labelled(val))

    def score(self, cp: Checkpoint) -> pd.Series:
        x = cp.features
        return pd.Series(self.xgboost.predict_proba(x)[:, 1], index=x.index, name="score").clip(
            0, 1
        )

    def save(self, folder: Path) -> None:
        """Write the trained model to a folder that already exists."""
        self.xgboost.save_model(folder / "per_account.json")

    @classmethod
    def load(cls, folder: Path) -> "PerAccountScorer":
        """A saved model, ready to score."""
        scorer = cls()
        scorer.xgboost = XGBClassifier()
        scorer.xgboost.load_model(folder / "per_account.json")
        return scorer


def _labelled(checkpoints: list[Checkpoint]) -> tuple[pd.DataFrame, pd.Series]:
    """The features and labels of the accounts that have a label, from all checkpoints."""
    for cp in checkpoints:
        if cp.labels is None:
            raise ValueError(f"the checkpoint {cp.ts} has no labels")
    x = pd.concat([cp.features.loc[cp.labels.index] for cp in checkpoints])
    return x, pd.concat([cp.labels for cp in checkpoints])
