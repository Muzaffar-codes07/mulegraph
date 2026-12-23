"""What every scoring model implements: MuleGraph and both baselines (rules, per-account)."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, runtime_checkable

import pandas as pd

if TYPE_CHECKING:  # so the baselines don't need PyTorch
    from torch_geometric.data import Data


@dataclass(frozen=True)
class Checkpoint:
    """Everything a model may see at one hourly checkpoint.

    Only evaluation code fills in labels, and only for training and validation.
    A model must never read them in `score`.
    """

    ts: pd.Timestamp
    features: pd.DataFrame  # one row per account, indexed by account_id
    graph: "Data | None" = None  # for graph models
    labels: pd.Series | None = None  # 1 = mule, 0 = not, indexed by account_id


@runtime_checkable
class BaseScorer(Protocol):
    name: str  # "mulegraph", "per_account" or "rules", as in scores.parquet

    def fit(self, train: list[Checkpoint], val: list[Checkpoint]) -> None:
        """Learn or tune. A model with nothing to learn does nothing here."""
        ...

    def score(self, cp: Checkpoint) -> pd.Series:
        """One score from 0 to 1 for every account in cp.features, indexed by account_id."""
        ...
