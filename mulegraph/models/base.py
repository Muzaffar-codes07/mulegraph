"""What every scoring model implements: MuleGraph and both baselines (rules, per-account)."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, runtime_checkable

import pandas as pd

if TYPE_CHECKING:
    from torch_geometric.data import Data


@dataclass(frozen=True)
class Checkpoint:
    """Everything a model may see at one hourly checkpoint.

    labels (1 = mule, 0 = not) are filled in only by evaluation code, and only for
    training and validation checkpoints. A model must never read them in `score`.
    """

    ts: pd.Timestamp
    features: pd.DataFrame  # account_features at ts, indexed by account_id
    graph: "Data | None" = None  # snapshot at ts, for graph models
    labels: pd.Series | None = None


@runtime_checkable
class BaseScorer(Protocol):
    name: str  # "mulegraph", "per_account" or "rules", as in scores.parquet

    def fit(self, train: list[Checkpoint], val: list[Checkpoint]) -> None: ...

    def score(self, cp: Checkpoint) -> pd.Series:
        """Scores in [0, 1], indexed by account_id, for the accounts in cp.features."""
        ...
