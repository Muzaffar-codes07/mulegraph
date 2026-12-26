"""The MuleGraph model: XGBoost on the account features plus the 32 numbers from the graph."""

import json
from dataclasses import asdict
from pathlib import Path

import pandas as pd
import torch
import yaml
from xgboost import XGBClassifier

from mulegraph.models.base import Checkpoint
from mulegraph.models.boosting import fit_xgboost
from mulegraph.models.graphsage import (
    CONFIG,
    GraphSettings,
    MuleSAGE,
    embeddings,
    fit_graphsage,
    load_settings,
)


class MuleGraphScorer:
    name = "mulegraph"

    network: MuleSAGE
    network_history: list[float]  # validation PR-AUC of the network alone, per epoch
    xgboost: XGBClassifier

    def __init__(self, settings: GraphSettings | None = None):
        self.settings = settings or load_settings()

    def fit(self, train: list[Checkpoint], val: list[Checkpoint]) -> None:
        """Train the network on the earlier checkpoints and XGBoost on the later ones.

        The network fits its own training data too well. If XGBoost learned from the same
        checkpoints, it would trust the graph numbers more than it should on new data.
        """
        early, late = _split(train)
        self.network, self.network_history = fit_graphsage(early, val, self.settings)
        self.xgboost = fit_xgboost(*self._labelled(late), *self._labelled(val))

    def score(self, cp: Checkpoint) -> pd.Series:
        x = self.inputs(cp)
        return pd.Series(self.xgboost.predict_proba(x)[:, 1], index=x.index, name="score")

    def inputs(self, cp: Checkpoint) -> pd.DataFrame:
        """What XGBoost sees: the features of every account, then its graph numbers.

        An account that isn't in the graph has empty graph numbers.
        """
        if cp.graph is None:
            raise ValueError(f"the checkpoint {cp.ts} needs a graph")
        return cp.features.join(embeddings(self.network, cp.graph))

    def save(self, folder: Path) -> None:
        """Write the trained model to a folder that already exists."""
        torch.save(self.network.state_dict(), folder / "network.pt")
        self.xgboost.save_model(folder / "xgboost.json")
        (folder / "settings.json").write_text(json.dumps(asdict(self.settings)), encoding="utf-8")

    @classmethod
    def load(cls, folder: Path) -> "MuleGraphScorer":
        """A saved model, ready to score. Its network_history isn't saved."""
        settings = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
        scorer = cls(GraphSettings(**settings))
        weights = torch.load(folder / "network.pt", weights_only=True)
        scorer.network = MuleSAGE(
            len(weights["mean"]), scorer.settings.hidden, scorer.settings.embedding
        )
        scorer.network.load_state_dict(weights)
        scorer.xgboost = XGBClassifier()
        scorer.xgboost.load_model(folder / "xgboost.json")
        return scorer

    def _labelled(self, checkpoints: list[Checkpoint]) -> tuple[pd.DataFrame, pd.Series]:
        x = pd.concat([self.inputs(cp).loc[cp.labels.index] for cp in checkpoints])
        return x, pd.concat([cp.labels for cp in checkpoints])


def _split(train: list[Checkpoint]) -> tuple[list[Checkpoint], list[Checkpoint]]:
    """The checkpoints in the first part of the training time, and those in the rest."""
    share = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))["graph_share"]
    train = sorted(train, key=lambda cp: cp.ts)
    end = train[0].ts + share * (train[-1].ts - train[0].ts)
    early = [cp for cp in train if cp.ts <= end]
    late = train[len(early) :]
    if not late:
        raise ValueError("the training time is too short to split into two parts")
    return early, late
