from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
import torch
from sklearn.metrics import average_precision_score
from torch_geometric.data import Data

from mulegraph.io import FEATURE_COLUMNS
from mulegraph.models.base import Checkpoint
from mulegraph.models.graphsage import MuleSAGE, embeddings, fit_graphsage, load_settings

SETTINGS = load_settings()
QUICK = replace(SETTINGS, max_epochs=3)
NOW = pd.Timestamp("2026-06-05 12:00")


def network(inputs: int = 2) -> MuleSAGE:
    torch.manual_seed(0)
    return MuleSAGE(inputs, SETTINGS.hidden, SETTINGS.embedding)


def checkpoint(x: list[list[float]], labels: dict[str, int]) -> Checkpoint:
    """Accounts a, b, c ... where each one pays the next."""
    names = list("abcdefgh"[: len(x)])
    pays = torch.tensor([range(len(x) - 1), range(1, len(x))], dtype=torch.long)
    graph = Data(x=torch.tensor(x), edge_index=pays, account_ids=names)
    features = pd.DataFrame(x, index=names)
    return Checkpoint(NOW, features, graph, pd.Series(labels, dtype="int64"))


@pytest.fixture(scope="module")
def fitted(world) -> MuleSAGE:
    return fit_graphsage(world.train, world.val, SETTINGS)[0]


def results(model: MuleSAGE, checkpoints: list[Checkpoint]) -> pd.DataFrame:
    """The network's own score and the label, for every labelled account."""
    rows = []
    for cp in checkpoints:
        with torch.no_grad():
            score = pd.Series(model(cp.graph.x, cp.graph.edge_index), cp.graph.account_ids)
        rows.append(pd.DataFrame({"score": score[cp.labels.index], "label": cp.labels}))
    return pd.concat(rows)


def test_the_graph_network_alone_beats_random(world, fitted):
    # The test rings were never in training, and random scores get the share of mules.
    found = results(fitted, world.test)
    mule_rate = found["label"].mean()
    assert 0 < mule_rate < 0.2
    assert average_precision_score(found["label"], found["score"]) > 3 * mule_rate


def test_the_same_seed_gives_the_same_output(world):
    def numbers(seed: int) -> pd.DataFrame:
        model, _ = fit_graphsage(world.train, world.val, replace(QUICK, seed=seed))
        return embeddings(model, world.test[-1].graph)

    first = numbers(42)
    torch.rand(1)  # someone else drawing a random number changes nothing
    pd.testing.assert_frame_equal(first, numbers(42))
    assert not np.allclose(first, numbers(43))


def test_every_account_gets_32_numbers(world, fitted):
    graph = world.test[-1].graph
    found = embeddings(fitted, graph)
    assert found.shape == (len(graph.account_ids), 32)
    assert found.index.tolist() == graph.account_ids
    assert np.isfinite(found.to_numpy()).all()


def test_paying_and_being_paid_are_different():
    x, pays = torch.tensor([[1.0, 2.0], [1.0, 2.0]]), torch.tensor([[0], [1]])
    payer, receiver = network().embed(x, pays)
    assert not torch.allclose(payer, receiver)


def test_the_numbers_cover_two_payments_in_each_direction():
    # a pays b, b pays c, and so on up to g. We look at d, in the middle.
    pays = torch.tensor([range(6), range(1, 7)])
    x = torch.ones(7, 2)
    model = network()
    before = model.embed(x, pays)[3]
    for account, seen in enumerate([False, True, True, True, True, True, False]):
        changed = x.clone()
        changed[account] = 5
        same = torch.equal(model.embed(changed, pays)[3], before)
        assert same != seen, f"account {account}"


def test_a_feature_that_never_varies_in_training_keeps_scale_1():
    # In the first days nobody has been dormant. Later someone has, for 30 days.
    model = network()
    model.fit_scale(torch.tensor([[0.0, 1.0], [0.0, 5.0], [0.0, 9.0]]))
    assert model.scale(torch.tensor([[30.0, 5.0]]))[0, 0] == pytest.approx(np.log1p(30))


def test_features_are_scaled_on_training_data_only(world):
    model, _ = fit_graphsage(world.train, world.val, QUICK)
    x = model.scale(torch.cat([cp.graph.x for cp in world.train]))
    varies = x.std(0) > 0
    np.testing.assert_allclose(x.mean(0), 0, atol=1e-3)
    np.testing.assert_allclose(x.std(0)[varies], 1, atol=1e-3)
    assert not varies[FEATURE_COLUMNS.index("dormant_days_before")]


def test_accounts_without_a_label_are_not_counted_as_clean():
    # b has no label. If it counted as clean, it would pull a, its twin, down.
    twins = [[5.0, 1.0], [5.0, 1.0], [0.0, 1.0], [0.0, 1.0]]
    cp = checkpoint(twins, {"a": 1, "c": 0, "d": 0})
    guessed = checkpoint(twins, {"a": 1, "b": 0, "c": 0, "d": 0})
    settings = replace(QUICK, max_epochs=1)
    with_gap, _ = fit_graphsage([cp], [cp], settings)
    with_guess, _ = fit_graphsage([guessed], [cp], settings)
    score = [m(cp.graph.x, cp.graph.edge_index)[1].item() for m in (with_gap, with_guess)]
    assert score[0] > score[1]


def test_a_checkpoint_with_no_labelled_account_changes_nothing():
    x = [[5.0, 1.0], [0.0, 1.0]]
    good, empty = checkpoint(x, {"a": 1, "b": 0}), checkpoint(x, {})
    model, _ = fit_graphsage([good], [good], QUICK)
    with_empty, _ = fit_graphsage([empty, good, empty], [empty, good], QUICK)
    found = [embeddings(m, good.graph) for m in (model, with_empty)]
    pd.testing.assert_frame_equal(*found, check_exact=True)


def test_training_stops_when_validation_stops_improving():
    cp = checkpoint([[5.0, 1.0], [0.0, 1.0]], {"a": 1, "b": 0})
    _, history = fit_graphsage([cp], [cp], replace(SETTINGS, learning_rate=0.0, patience=4))
    assert len(history) == 5  # the first epoch, then four without a gain


def test_the_best_epoch_is_kept(world):
    # With the validation labels turned around, the more it learns, the worse it does.
    val = [replace(cp, labels=1 - cp.labels) for cp in world.val]
    model, history = fit_graphsage(world.train, val, replace(SETTINGS, patience=3))
    assert history[-1] < max(history)
    found = results(model, val)
    assert average_precision_score(found["label"], found["score"]) == pytest.approx(max(history))


@pytest.mark.parametrize("part", ["training", "validation"])
def test_data_without_a_mule_is_an_error(part):
    x = [[5.0, 1.0], [0.0, 1.0]]
    good, clean = checkpoint(x, {"a": 1, "b": 0}), checkpoint(x, {"a": 0, "b": 0})
    parts = {"training": good, "validation": good, part: clean}
    with pytest.raises(ValueError, match=f"{part} .*mule"):
        fit_graphsage([parts["training"]], [parts["validation"]], QUICK)


@pytest.mark.parametrize("missing", ["graph", "labels"])
def test_a_checkpoint_without_graph_or_labels_is_an_error(missing):
    cp = checkpoint([[5.0, 1.0], [0.0, 1.0]], {"a": 1, "b": 0})
    with pytest.raises(ValueError, match=missing):
        fit_graphsage([replace(cp, **{missing: None})], [cp], QUICK)
