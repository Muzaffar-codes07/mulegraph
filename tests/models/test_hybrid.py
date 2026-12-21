"""HybridModel: MuleSAGE embeddings plus features into XGBoost (04 TRD, Models)."""

import dataclasses
import time

import numpy as np
import pandas as pd
import pytest
import torch
from sklearn.metrics import average_precision_score

from mulegraph.models.base import BaseScorer, Checkpoint
from mulegraph.models.hybrid import HybridModel, ModelConfig, load_config, split_for_stacking

from .conftest import by_day

FAST = ModelConfig(max_epochs=5, patience=5, xgb_trees=20)


@pytest.fixture(scope="module")
def fitted(cps) -> HybridModel:
    model = HybridModel(FAST)
    model.fit(by_day(cps, 1, 7), by_day(cps, 8, 9))
    return model


def test_config_file_holds_the_trd_values():
    assert load_config() == ModelConfig()
    c = ModelConfig()
    assert (c.hidden, c.embed, c.lr, c.max_epochs, c.patience) == (64, 32, 0.001, 100, 10)
    assert (c.train_every_hours, c.gnn_share) == (6, 0.6)
    assert (c.xgb_max_depth, c.xgb_trees, c.xgb_lr) == (6, 400, 0.05)


def test_config_file_can_override_a_value(tmp_path):
    path = tmp_path / "model.yaml"
    path.write_text("xgb_trees: 50\n")
    assert load_config(path) == dataclasses.replace(ModelConfig(), xgb_trees=50)


def test_gnn_gets_the_first_60_percent_of_training_time(cps):
    train = by_day(cps, 1, 7)
    gnn, xgb = split_for_stacking(train, 0.6)
    assert gnn and xgb
    assert max(cp.ts for cp in gnn) < min(cp.ts for cp in xgb)
    cut = train[0].ts + 0.6 * (train[-1].ts - train[0].ts)
    assert all(cp.ts <= cut for cp in gnn) and all(cp.ts > cut for cp in xgb)


def test_hybrid_is_a_base_scorer(fitted):
    assert isinstance(fitted, BaseScorer)
    assert fitted.name == "mulegraph"


def test_scores_cover_every_featured_account(fitted, cps):
    cp = cps[-1]
    s = fitted.score(cp)
    assert s.index.equals(cp.features.index)
    assert s.between(0, 1).all()


def test_scoring_never_reads_labels(fitted, cps):
    cp = cps[-1]
    blind = Checkpoint(cp.ts, cp.features, cp.graph, labels=None)
    pd.testing.assert_series_equal(fitted.score(cp), fitted.score(blind))


def test_embeddings_are_32_numbers_per_account(fitted, cps):
    emb = fitted.embeddings(cps[-1])
    assert emb.shape == (len(cps[-1].features), 32)
    assert emb.index.equals(cps[-1].features.index)


def test_same_seed_gives_the_same_scores(fitted, cps):
    again = HybridModel(FAST)
    again.fit(by_day(cps, 1, 7), by_day(cps, 8, 9))
    pd.testing.assert_series_equal(fitted.score(cps[-1]), again.score(cps[-1]))


def test_scoring_without_a_graph_is_an_error(fitted, cps):
    with pytest.raises(ValueError, match="graph"):
        fitted.score(Checkpoint(cps[-1].ts, cps[-1].features))


def test_training_without_any_mules_is_an_error(cps):
    def no_mules(cp: Checkpoint) -> Checkpoint:
        return dataclasses.replace(cp, labels=cp.labels * 0)

    with pytest.raises(ValueError, match="mule"):
        HybridModel(FAST).fit([no_mules(cp) for cp in by_day(cps, 1, 7)], by_day(cps, 8, 9))


def test_model_beats_random(cps):
    started = time.perf_counter()
    model = HybridModel()  # the full 04 TRD settings
    model.fit(by_day(cps, 1, 7), by_day(cps, 8, 9))
    test = by_day(cps, 10, 12)
    y = np.concatenate([cp.labels.to_numpy() for cp in test])
    s = np.concatenate([model.score(cp).reindex(cp.labels.index).to_numpy() for cp in test])
    seconds = time.perf_counter() - started
    gnn = np.concatenate([_gnn_logits(model, cp) for cp in test])

    base_rate = y.mean()
    assert 0 < base_rate < 0.5
    assert average_precision_score(y, s) > 2 * base_rate
    # The embedding must carry signal of its own, not ride on the features.
    assert average_precision_score(y, gnn) > 2 * base_rate
    assert seconds < 120


def _gnn_logits(model: HybridModel, cp: Checkpoint) -> np.ndarray:
    with torch.no_grad():
        logits = model.gnn(cp.graph.x, cp.graph.edge_index).numpy()
    return pd.Series(logits, index=cp.graph.account_ids).reindex(cp.labels.index).to_numpy()
