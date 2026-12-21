import pandas as pd

from mulegraph.models.base import BaseScorer, Checkpoint


class ConstantScorer:
    name = "constant"

    def fit(self, train: list[Checkpoint], val: list[Checkpoint]) -> None:
        pass

    def score(self, cp: Checkpoint) -> pd.Series:
        return pd.Series(0.5, index=cp.features.index)


def test_any_class_with_the_right_methods_is_a_scorer():
    cp = Checkpoint(ts=pd.Timestamp("2026-06-01 10:00"), features=pd.DataFrame(index=["A000001"]))
    scorer = ConstantScorer()
    assert isinstance(scorer, BaseScorer)
    assert scorer.score(cp).to_dict() == {"A000001": 0.5}
    assert cp.graph is None and cp.labels is None


def test_a_class_missing_score_is_not_a_scorer():
    class Half:
        name = "half"

        def fit(self, train, val):
            pass

    assert not isinstance(Half(), BaseScorer)
