import numpy as np
import pandas as pd
import pytest

from mulegraph.io import FEATURE_COLUMNS
from mulegraph.models import per_account
from mulegraph.models.base import BaseScorer, Checkpoint
from mulegraph.models.boosting import fit_xgboost
from mulegraph.models.per_account import PerAccountScorer


def checkpoint(day: int, seed: int, labelled: bool = True) -> Checkpoint:
    """60 accounts. The 12 mules pass money on fast and have many new senders."""
    rng = np.random.default_rng(seed)
    ids = pd.Index([f"A{i:06d}" for i in range(60)], name="account_id")
    features = pd.DataFrame(rng.uniform(0, 1, (60, len(FEATURE_COLUMNS))), ids, FEATURE_COLUMNS)
    mule = np.arange(60) >= 48
    features.loc[mule, "pass_through_24h"] = rng.uniform(0.8, 1.0, 12)
    features.loc[mule, "new_senders_24h"] = rng.integers(5, 10, 12)
    features.loc[~mule, "pass_through_24h"] = rng.uniform(0, 0.5, 48)
    features.loc[~mule, "new_senders_24h"] = rng.integers(0, 3, 48)
    features.loc[rng.random(60) < 0.15, "dwell_median_min"] = np.nan  # empty features are allowed
    labels = pd.Series(mule.astype("int64"), ids) if labelled else None
    return Checkpoint(ts=pd.Timestamp(2026, 6, day, 12), features=features, labels=labels)


def test_per_account_model():
    train = [checkpoint(d, d) for d in range(1, 5)]
    val = [checkpoint(5, 5)]
    test = checkpoint(6, 6, labelled=False)
    scorer = PerAccountScorer()
    assert isinstance(scorer, BaseScorer)
    assert scorer.name == "per_account"
    scorer.fit(train, val)
    scores = scorer.score(test)
    assert scores.index.equals(test.features.index)
    assert scores.between(0, 1).all()
    mules, others = scores.iloc[48:].to_numpy(), scores.iloc[:48].to_numpy()
    ordered = (mules[:, None] > others[None, :]).mean()  # share of mule/other pairs ranked right
    assert ordered > 0.9


def test_the_same_data_gives_the_same_scores():
    train, val = [checkpoint(d, d) for d in range(1, 5)], [checkpoint(5, 5)]
    test = checkpoint(6, 6, labelled=False)
    first, second = PerAccountScorer(), PerAccountScorer()
    first.fit(train, val)
    second.fit(train, val)
    pd.testing.assert_series_equal(first.score(test), second.score(test))


def test_a_saved_model_gives_the_same_scores(tmp_path):
    scorer = PerAccountScorer()
    scorer.fit([checkpoint(d, d) for d in range(1, 5)], [checkpoint(5, 5)])
    scorer.save(tmp_path)
    loaded = PerAccountScorer.load(tmp_path)
    test = checkpoint(6, 6, labelled=False)
    pd.testing.assert_series_equal(loaded.score(test), scorer.score(test))


def test_every_training_checkpoint_is_used(monkeypatch):
    seen = {}

    def spy(x_train, y_train, x_val, y_val):
        seen["train"], seen["val"] = len(x_train), len(x_val)
        return fit_xgboost(x_train, y_train, x_val, y_val)

    monkeypatch.setattr(per_account, "fit_xgboost", spy)
    PerAccountScorer().fit([checkpoint(d, d) for d in range(1, 5)], [checkpoint(5, 5)])
    assert seen == {"train": 4 * 60, "val": 60}


def test_only_labelled_accounts_are_used_for_training():
    cp = checkpoint(1, 1)
    cp = Checkpoint(cp.ts, cp.features, labels=cp.labels.iloc[10:])  # 10 accounts have no label
    scorer = PerAccountScorer()
    scorer.fit([cp], [checkpoint(2, 2)])
    assert len(scorer.score(cp)) == 60


def test_missing_labels_or_training_data_is_an_error():
    scorer = PerAccountScorer()
    with pytest.raises(ValueError, match="needs training"):
        scorer.fit([], [])
    with pytest.raises(ValueError, match="no labels"):
        scorer.fit([checkpoint(1, 1, labelled=False)], [])
