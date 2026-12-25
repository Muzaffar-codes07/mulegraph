"""The graph network: it turns each account's surroundings into 32 numbers.

Each layer has two GraphSAGE parts from PyTorch Geometric. One averages over the accounts that
paid this one, the other over the accounts it paid. After two layers, an account's numbers
depend on every account up to two payments away.

GraphSAGE has no place for what an edge carries, so edge_attr isn't used. Amounts and timing
reach the network through the account features.
"""

import copy
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import yaml
from sklearn.metrics import average_precision_score
from torch import Tensor, nn
from torch_geometric.data import Data
from torch_geometric.nn import SAGEConv

from mulegraph.models.base import Checkpoint

CONFIG = Path(__file__).resolve().parents[2] / "configs" / "model.yaml"


@dataclass(frozen=True)
class GraphSettings:
    hidden: int
    embedding: int
    learning_rate: float
    max_epochs: int
    patience: int
    seed: int


def load_settings(path: Path = CONFIG) -> GraphSettings:
    return GraphSettings(**yaml.safe_load(path.read_text(encoding="utf-8"))["graphsage"])


class InAndOut(nn.Module):
    """One layer: half of its numbers from money in, half from money out."""

    def __init__(self, inputs: int, outputs: int):
        super().__init__()
        self.money_in = SAGEConv(inputs, outputs // 2)
        self.money_out = SAGEConv(inputs, outputs - outputs // 2)

    def forward(self, x: Tensor, edge_index: Tensor) -> Tensor:
        # A SAGEConv passes messages along the arrows, so an account hears from its payers.
        # With the arrows turned around, it hears from the accounts it paid.
        return torch.cat(
            [self.money_in(x, edge_index), self.money_out(x, edge_index.flip(0))], dim=1
        )


class MuleSAGE(nn.Module):
    def __init__(self, inputs: int, hidden: int, embedding: int):
        super().__init__()
        self.layer1 = InAndOut(inputs, hidden)
        self.layer2 = InAndOut(hidden, embedding)
        self.head = nn.Linear(embedding, 1)
        self.register_buffer("mean", torch.zeros(inputs))
        self.register_buffer("std", torch.ones(inputs))

    def fit_scale(self, x: Tensor) -> None:
        """Learn the usual size and spread of each feature, from training data only."""
        x = _shrink(x)
        self.mean = x.mean(0)
        # A feature that never varies in training has no spread to divide by. A tiny number in
        # its place would turn later values into millions.
        varies = x.amax(0) > x.amin(0)
        self.std = torch.where(varies, x.std(0), 1.0)

    def scale(self, x: Tensor) -> Tensor:
        return (_shrink(x) - self.mean) / self.std

    def embed(self, x: Tensor, edge_index: Tensor) -> Tensor:
        x = torch.relu(self.layer1(self.scale(x), edge_index))
        return self.layer2(x, edge_index)

    def forward(self, x: Tensor, edge_index: Tensor) -> Tensor:
        """The network's own score, for training it. Higher means more like a mule."""
        return self.head(torch.relu(self.embed(x, edge_index))).squeeze(1)


def fit_graphsage(
    train: list[Checkpoint], val: list[Checkpoint], settings: GraphSettings
) -> tuple[MuleSAGE, list[float]]:
    """Train on every checkpoint once per epoch, and keep the epoch with the best validation PR-AUC.

    Also returns that PR-AUC for each epoch. Accounts without a label are still in the graph,
    but the network isn't told anything about them.
    """
    train_set = _with_labels(train, "training")
    val_set = _with_labels(val, "validation")
    labels = torch.cat([y for _, _, y in train_set])
    mules = labels.sum()
    loss_of = nn.BCEWithLogitsLoss(pos_weight=(len(labels) - mules) / mules)

    # Its own random numbers, so nothing else in the program can change the result.
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(settings.seed)
        model = MuleSAGE(train[0].graph.num_features, settings.hidden, settings.embedding)
    model.fit_scale(torch.cat([graph.x for graph, _, _ in train_set]))
    optimizer = torch.optim.Adam(model.parameters(), lr=settings.learning_rate)

    history: list[float] = []
    best, best_state = -1.0, {}
    since_best = 0
    for _ in range(settings.max_epochs):
        for graph, rows, y in train_set:
            optimizer.zero_grad()
            loss_of(model(graph.x, graph.edge_index)[rows], y).backward()
            optimizer.step()
        history.append(_pr_auc(model, val_set))
        since_best += 1
        if history[-1] > best:
            best, best_state, since_best = history[-1], copy.deepcopy(model.state_dict()), 0
        if since_best == settings.patience:
            break
    model.load_state_dict(best_state)
    return model, history


@torch.no_grad()
def embeddings(model: MuleSAGE, graph: Data) -> pd.DataFrame:
    """The network's numbers for every account in the graph, indexed by account_id."""
    numbers = model.embed(graph.x, graph.edge_index).numpy()
    columns = [f"graph_{i:02d}" for i in range(numbers.shape[1])]
    index = pd.Index(graph.account_ids, name="account_id")
    return pd.DataFrame(numbers, index=index, columns=columns)


def _shrink(x: Tensor) -> Tensor:
    """A log on both sides of zero: counts and minutes run from 0 to thousands."""
    return x.sign() * x.abs().log1p()


def _with_labels(checkpoints: list[Checkpoint], part: str) -> list[tuple[Data, Tensor, Tensor]]:
    """Each graph, the rows of its accounts that have a label, and those labels."""
    found = []
    for cp in checkpoints:
        if cp.graph is None or cp.labels is None:
            raise ValueError(f"the {part} checkpoint {cp.ts} needs a graph and labels")
        labels = cp.labels.reindex(cp.graph.account_ids).to_numpy(dtype="float32")
        rows = np.flatnonzero(~np.isnan(labels))
        if len(rows):  # an empty one would still move the network a little
            found.append((cp.graph, torch.from_numpy(rows), torch.from_numpy(labels[rows])))
    if not any(y.any() for _, _, y in found):
        raise ValueError(f"the {part} checkpoints have no mule in them")
    return found


@torch.no_grad()
def _pr_auc(model: MuleSAGE, checkpoints: list[tuple[Data, Tensor, Tensor]]) -> float:
    scores = torch.cat([model(graph.x, graph.edge_index)[rows] for graph, rows, _ in checkpoints])
    labels = torch.cat([y for _, _, y in checkpoints])
    return float(average_precision_score(labels.numpy(), scores.numpy()))
