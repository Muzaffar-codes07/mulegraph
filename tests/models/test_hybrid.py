import time
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from sklearn.metrics import average_precision_score

from mulegraph.io import FEATURE_COLUMNS
from mulegraph.models import hybrid
from mulegraph.models.base import BaseScorer
from mulegraph.models.graphsage import embeddings, load_settings
from mulegraph.models.hybrid import MuleGraphScorer

QUICK = replace(load_settings(), max_epochs=3)


@pytest.fixture(scope="module")
def quick(world) -> MuleGraphScorer:
    scorer = MuleGraphScorer(QUICK)
    scorer.fit(world.train, world.val)
    return scorer


def test_model_beats_random(world):
    start = time.perf_counter()
    scorer = MuleGraphScorer()
    scorer.fit(world.train, world.val)
    scores = pd.concat([scorer.score(cp)[cp.labels.index] for cp in world.test])
    labels = pd.concat([cp.labels for cp in world.test])
    assert time.perf_counter() - start < 120
    # Random scores get the share of mules. The test rings were never in training.
    assert average_precision_score(labels, scores) > 3 * labels.mean()


def test_it_is_a_scorer(quick):
    assert isinstance(quick, BaseScorer)
    assert quick.name == "mulegraph"


def test_every_account_gets_a_score_from_0_to_1(world, quick):
    cp = world.test[-1]
    scores = quick.score(cp)
    assert scores.index.equals(cp.features.index)
    assert scores.between(0, 1).all()
    assert scores.nunique() > 50  # the queue needs a ranking, not a yes or no


def test_score_never_reads_labels(world, quick):
    cp = world.test[-1]
    expected = quick.score(cp)
    for labels in (None, 1 - cp.labels):
        pd.testing.assert_series_equal(quick.score(replace(cp, labels=labels)), expected)


def test_the_same_seed_gives_the_same_scores(world, quick):
    again = MuleGraphScorer(QUICK)
    again.fit(world.train, world.val)
    cp = world.test[-1]
    pd.testing.assert_series_equal(again.score(cp), quick.score(cp), check_exact=True)

    other = MuleGraphScorer(replace(QUICK, seed=43))
    other.fit(world.train, world.val)
    assert not other.score(cp).equals(quick.score(cp))


def test_the_network_and_xgboost_learn_from_different_times(world, monkeypatch):
    seen = {}

    def fit_graphsage(train, val, settings):
        seen["network"], seen["network_val"] = train, val
        return real_graphsage(train, val, settings)

    def fit_xgboost(x, y, val_x, val_y):
        seen["xgboost"], seen["xgboost_val"] = (x, y), (val_x, val_y)
        return real_xgboost(x, y, val_x, val_y)

    real_graphsage, real_xgboost = hybrid.fit_graphsage, hybrid.fit_xgboost
    monkeypatch.setattr(hybrid, "fit_graphsage", fit_graphsage)
    monkeypatch.setattr(hybrid, "fit_xgboost", fit_xgboost)
    scorer = MuleGraphScorer(QUICK)
    scorer.fit(world.train[::-1], world.val)  # in any order

    # 24 checkpoints, 6 hours apart. The first 60% of the time ends during the 14th.
    assert [cp.ts for cp in seen["network"]] == [cp.ts for cp in world.train[:14]]
    assert [cp.ts for cp in seen["network_val"]] == [cp.ts for cp in world.val]
    for part, checkpoints in [("xgboost", world.train[14:]), ("xgboost_val", world.val)]:
        x, y = seen[part]
        rows = pd.concat([scorer.inputs(cp).loc[cp.labels.index] for cp in checkpoints])
        pd.testing.assert_frame_equal(x, rows)
        pd.testing.assert_series_equal(y, pd.concat([cp.labels for cp in checkpoints]))


def test_xgboost_sees_the_features_and_the_32_graph_numbers(world, quick):
    cp = world.test[-1]
    x = quick.inputs(cp)
    graph_columns = [f"graph_{i:02d}" for i in range(32)]
    assert x.columns.tolist() == [*FEATURE_COLUMNS, *graph_columns]
    pd.testing.assert_frame_equal(x[list(FEATURE_COLUMNS)], cp.features)
    pd.testing.assert_frame_equal(x[graph_columns], embeddings(quick.network, cp.graph))


def test_an_hour_without_any_account_gives_no_scores(world, quick):
    cp = world.test[-1]
    graph = cp.graph.clone()
    graph.x, graph.edge_index, graph.account_ids = graph.x[:0], graph.edge_index[:, :0], []
    assert len(quick.score(replace(cp, features=cp.features[:0], graph=graph))) == 0


def test_a_checkpoint_without_a_graph_is_an_error(world, quick):
    with pytest.raises(ValueError, match="graph"):
        quick.score(replace(world.test[-1], graph=None))


def test_too_little_training_time_is_an_error(world):
    with pytest.raises(ValueError, match="two parts"):
        MuleGraphScorer(QUICK).fit(world.train[-1:], world.val)


def test_accounts_missing_from_the_graph_still_get_a_score(world, quick):
    # A graph with a shorter window can have fewer accounts than the features.
    cp = world.test[-1]
    extra = pd.concat([cp.features, cp.features.iloc[:1].set_axis(["A999999"])])
    scores = quick.score(replace(cp, features=extra))
    assert np.isfinite(scores["A999999"])
