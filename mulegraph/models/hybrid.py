"""HybridModel ("mulegraph"): MuleSAGE embeddings plus per-account features into XGBoost.

Training (04 TRD, Models):
1. Keep one training checkpoint per `train_every_hours`.
2. Train MuleSAGE on the first `gnn_share` of training time, early-stopping on val PR-AUC.
3. Train XGBoost on [features, 32 embedding numbers] from the remaining training time,
   so it never sees embeddings of nodes the GNN memorised.

Labels come only through Checkpoint.labels; `score` never reads them.
"""

import dataclasses
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import yaml
from xgboost import XGBClassifier

from mulegraph.io import FEATURE_COLUMNS
from mulegraph.models.base import Checkpoint
from mulegraph.models.graphsage import Labelled, MuleSAGE, fit_mulesage

CONFIG = Path(__file__).resolve().parents[2] / "configs" / "model.yaml"


@dataclass(frozen=True)
class ModelConfig:
    hidden: int = 64
    embed: int = 32
    lr: float = 0.001
    max_epochs: int = 100
    patience: int = 10
    train_every_hours: int = 6
    gnn_share: float = 0.6
    xgb_max_depth: int = 6
    xgb_trees: int = 400
    xgb_lr: float = 0.05
    seed: int = 42


def load_config(path: Path = CONFIG) -> ModelConfig:
    """ModelConfig with the values in `path` replacing the defaults."""
    values = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return dataclasses.replace(ModelConfig(), **values)


def thin(cps: list[Checkpoint], every_hours: int) -> list[Checkpoint]:
    """Keep checkpoints at least `every_hours` apart, starting from the first."""
    kept: list[Checkpoint] = []
    for cp in sorted(cps, key=lambda cp: cp.ts):
        if not kept or cp.ts - kept[-1].ts >= pd.Timedelta(hours=every_hours):
            kept.append(cp)
    return kept


def split_for_stacking(
    train: list[Checkpoint], share: float
) -> tuple[list[Checkpoint], list[Checkpoint]]:
    """(first `share` of the training time span, the rest)."""
    cps = sorted(train, key=lambda cp: cp.ts)
    cut = cps[0].ts + share * (cps[-1].ts - cps[0].ts)
    gnn = [cp for cp in cps if cp.ts <= cut]
    xgb = [cp for cp in cps if cp.ts > cut]
    if not gnn or not xgb:
        raise ValueError("need training checkpoints on both sides of the GNN/XGBoost split")
    return gnn, xgb


class HybridModel:
    name = "mulegraph"

    def __init__(self, config: ModelConfig | None = None):
        self.config = config or ModelConfig()
        self.gnn: MuleSAGE | None = None
        self.xgb: XGBClassifier | None = None
        self.gnn_history: list[float] = []

    @property
    def embedding_columns(self) -> list[str]:
        return [f"emb_{i:02d}" for i in range(self.config.embed)]

    def fit(self, train: list[Checkpoint], val: list[Checkpoint]) -> None:
        c = self.config
        gnn_part, xgb_part = split_for_stacking(thin(train, c.train_every_hours), c.gnn_share)
        self.gnn, self.gnn_history = fit_mulesage(
            [_labelled(cp) for cp in gnn_part],
            [_labelled(cp) for cp in val],
            hidden=c.hidden,
            embed=c.embed,
            lr=c.lr,
            max_epochs=c.max_epochs,
            patience=c.patience,
            seed=c.seed,
        )

        x, y = self._table(xgb_part)
        pos = int(y.sum())
        if pos == 0:
            raise ValueError("the XGBoost training checkpoints have no mule labels")
        val_x, val_y = self._table(val)
        self.xgb = XGBClassifier(
            n_estimators=c.xgb_trees,
            max_depth=c.xgb_max_depth,
            learning_rate=c.xgb_lr,
            scale_pos_weight=(len(y) - pos) / pos,
            eval_metric="aucpr",
            tree_method="hist",
            random_state=c.seed,
            n_jobs=1,  # same scores on every machine
        )
        self.xgb.fit(x, y, eval_set=[(val_x, val_y)], verbose=False)

    def embeddings(self, cp: Checkpoint) -> pd.DataFrame:
        """The 32 MuleSAGE numbers for each account in cp.features."""
        if cp.graph is None:
            raise ValueError("mulegraph needs the checkpoint's graph snapshot")
        if self.gnn is None:
            raise RuntimeError("call fit before scoring")
        with torch.no_grad():
            emb = self.gnn.embed(cp.graph.x, cp.graph.edge_index).numpy()
        frame = pd.DataFrame(emb, index=cp.graph.account_ids, columns=self.embedding_columns)
        return frame.reindex(cp.features.index)

    def inputs(self, cp: Checkpoint) -> pd.DataFrame:
        """What XGBoost sees: the features, then the embedding. SHAP explains these columns."""
        return pd.concat([cp.features[list(FEATURE_COLUMNS)], self.embeddings(cp)], axis=1)

    def score(self, cp: Checkpoint) -> pd.Series:
        x = self.inputs(cp)
        if self.xgb is None:
            raise RuntimeError("call fit before scoring")
        p = self.xgb.predict_proba(x)[:, 1] if len(x) else np.array([], dtype="float64")
        return pd.Series(p.astype("float64"), index=cp.features.index, name="score")

    def _table(self, cps: list[Checkpoint]) -> tuple[pd.DataFrame, np.ndarray]:
        xs, ys = [], []
        for cp in cps:
            labels = _labels(cp).reindex(cp.features.index).dropna()
            xs.append(self.inputs(cp).loc[labels.index])
            ys.append(labels.to_numpy())
        return pd.concat(xs), np.concatenate(ys)


def _labels(cp: Checkpoint) -> pd.Series:
    if cp.labels is None:
        raise ValueError(f"training checkpoint {cp.ts} has no labels")
    return cp.labels


def _labelled(cp: Checkpoint) -> Labelled:
    if cp.graph is None:
        raise ValueError(f"checkpoint {cp.ts} has no graph snapshot")
    y = _labels(cp).reindex(cp.graph.account_ids)
    return Labelled(
        cp.graph,
        torch.tensor(y.fillna(0).to_numpy(), dtype=torch.float32),
        torch.tensor(y.notna().to_numpy()),
    )
