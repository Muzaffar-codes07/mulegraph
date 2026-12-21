"""MuleSAGE: GraphSAGE over incoming and outgoing payments (04 TRD, Models)."""

import torch
from torch_geometric.data import Data

from mulegraph.io import FEATURE_COLUMNS
from mulegraph.models.graphsage import MuleSAGE

F = len(FEATURE_COLUMNS)


def chain() -> Data:
    """0 -> 1 -> 2, plus node 3 with no payments in the window."""
    torch.manual_seed(0)
    return Data(x=torch.rand(4, F) * 100, edge_index=torch.tensor([[0, 1], [1, 2]]))


def test_embedding_has_32_numbers_per_account():
    model = MuleSAGE(F)
    data = chain()
    assert model.embed(data.x, data.edge_index).shape == (4, 32)
    assert model(data.x, data.edge_index).shape == (4,)


def test_incoming_and_outgoing_payments_are_told_apart():
    torch.manual_seed(1)
    model = MuleSAGE(F).eval()
    data = chain()
    forward = model.embed(data.x, data.edge_index)
    reverse = model.embed(data.x, data.edge_index.flip(0))
    # Node 1 receives from 0 and pays 2; reversing the edges swaps those roles.
    assert not torch.allclose(forward[1], reverse[1])


def test_account_with_no_payments_still_gets_an_embedding():
    model = MuleSAGE(F).eval()
    data = chain()
    assert torch.isfinite(model.embed(data.x, data.edge_index)[3]).all()


def test_scaler_makes_training_features_zero_mean():
    model = MuleSAGE(F)
    x = torch.rand(50, F) * torch.logspace(0, 4, F)
    model.fit_scaler(x)
    z = model.scale(x)
    assert torch.allclose(z.mean(0), torch.zeros(F), atol=1e-4)


def test_feature_constant_in_training_does_not_explode_later():
    # Dormancy is 0 for everyone early in the data, then 60 days for a woken account.
    model = MuleSAGE(F)
    x = torch.rand(50, F)
    x[:, 0] = 0
    model.fit_scaler(x)
    later = torch.zeros(1, F)
    later[0, 0] = 60
    assert model.scale(later)[0, 0] < 10
