"""MuleSAGE: GraphSAGE over incoming and outgoing payments (04 TRD, Models).

Each layer runs one mean-aggregating SAGEConv over incoming payments (who paid me) and
another over outgoing payments (whom I paid), and concatenates the two halves. Two layers
give hidden size 64 and a 32-number embedding per account. A linear head on the embedding
gives the logit that the GNN is trained on; XGBoost later uses the embedding itself.

Edge attributes (count, amount, timing) are not used: SAGEConv has no edge inputs, and the
per-account features already carry amounts and timing.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import torch
from sklearn.metrics import average_precision_score
from torch import nn
from torch_geometric.data import Data
from torch_geometric.nn import SAGEConv


class DirectedSAGE(nn.Module):
    """One layer: half the outputs from payments in, half from payments out."""

    def __init__(self, in_dim: int, out_dim: int):
        super().__init__()
        self.incoming = SAGEConv(in_dim, out_dim // 2, aggr="mean")
        self.outgoing = SAGEConv(in_dim, out_dim - out_dim // 2, aggr="mean")

    def forward(self, x: torch.Tensor, edge_index: torch.Tensor) -> torch.Tensor:
        # SAGEConv passes messages src -> dst, so a node hears from the accounts that paid it.
        return torch.cat(
            [self.incoming(x, edge_index), self.outgoing(x, edge_index.flip(0))], dim=1
        )


class MuleSAGE(nn.Module):
    def __init__(self, in_dim: int, hidden: int = 64, embed: int = 32):
        super().__init__()
        self.layer1 = DirectedSAGE(in_dim, hidden)
        self.layer2 = DirectedSAGE(hidden, embed)
        self.head = nn.Linear(embed, 1)
        self.register_buffer("mean", torch.zeros(in_dim))
        self.register_buffer("std", torch.ones(in_dim))

    def fit_scaler(self, x: torch.Tensor) -> None:
        """Learn the feature scaling from training nodes; counts and rupees span decades."""
        z = _signed_log(x)
        std = z.std(0)
        self.mean = z.mean(0)
        # A feature that never varies in training (dormancy early in the data) keeps scale 1;
        # dividing by its tiny std would blow later values up to millions.
        self.std = torch.where(std < 1e-3, torch.ones_like(std), std)

    def scale(self, x: torch.Tensor) -> torch.Tensor:
        return (_signed_log(x) - self.mean) / self.std

    def embed(self, x: torch.Tensor, edge_index: torch.Tensor) -> torch.Tensor:
        h = torch.relu(self.layer1(self.scale(x), edge_index))
        return self.layer2(h, edge_index)

    def forward(self, x: torch.Tensor, edge_index: torch.Tensor) -> torch.Tensor:
        return self.head(torch.relu(self.embed(x, edge_index))).squeeze(-1)


def _signed_log(x: torch.Tensor) -> torch.Tensor:
    return torch.sign(x) * torch.log1p(x.abs())


@dataclass(frozen=True)
class Labelled:
    """A snapshot with labels for the nodes that have one (mask) and 0/1 targets (y)."""

    graph: Data
    y: torch.Tensor
    mask: torch.Tensor


def fit_mulesage(
    train: Sequence[Labelled],
    val: Sequence[Labelled],
    hidden: int = 64,
    embed: int = 32,
    lr: float = 0.001,
    max_epochs: int = 100,
    patience: int = 10,
    seed: int = 42,
) -> tuple[MuleSAGE, list[float]]:
    """Train on every training snapshot each epoch; keep the epoch with the best val PR-AUC.

    Returns the model and the validation PR-AUC of each epoch.
    """
    torch.manual_seed(seed)
    pos = sum(int(g.y[g.mask].sum()) for g in train)
    total = sum(int(g.mask.sum()) for g in train)
    if pos == 0:
        raise ValueError("the GNN training checkpoints have no mule labels")
    if not any(g.y[g.mask].sum() > 0 for g in val):
        raise ValueError("the validation checkpoints have no mule labels")

    model = MuleSAGE(train[0].graph.num_node_features, hidden, embed)
    model.fit_scaler(torch.cat([g.graph.x[g.mask] for g in train]))
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=torch.tensor((total - pos) / pos))
    opt = torch.optim.Adam(model.parameters(), lr=lr)

    best, best_state, history, waited = -1.0, None, [], 0
    for _ in range(max_epochs):
        model.train()
        for g in train:
            opt.zero_grad()
            logits = model(g.graph.x, g.graph.edge_index)
            loss_fn(logits[g.mask], g.y[g.mask]).backward()
            opt.step()
        score = _pr_auc(model, val)
        history.append(score)
        if score > best:
            best, waited = score, 0
            best_state = {k: v.clone() for k, v in model.state_dict().items()}
        else:
            waited += 1
            if waited >= patience:
                break
    model.load_state_dict(best_state)
    return model.eval(), history


@torch.no_grad()
def _pr_auc(model: MuleSAGE, graphs: Sequence[Labelled]) -> float:
    model.eval()
    ys, ss = [], []
    for g in graphs:
        ys.append(g.y[g.mask].numpy())
        ss.append(model(g.graph.x, g.graph.edge_index)[g.mask].numpy())
    return float(average_precision_score(np.concatenate(ys), np.concatenate(ss)))
