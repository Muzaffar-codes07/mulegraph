import pandas as pd

from mulegraph.models.base import BaseScorer, Checkpoint


class ShareOfLargest:
    """A small example: the more an account received, the higher its score."""

    name = "rules"

    def fit(self, train: list[Checkpoint], val: list[Checkpoint]) -> None:
        self.largest = max(cp.features["in_amt_24h"].max() for cp in train)

    def score(self, cp: Checkpoint) -> pd.Series:
        return (cp.features["in_amt_24h"] / self.largest).clip(0, 1)


def checkpoint(day: int, amounts: list[float]) -> Checkpoint:
    accounts = pd.Index([f"A{i:06d}" for i in range(len(amounts))], name="account_id")
    features = pd.DataFrame({"in_amt_24h": amounts}, index=accounts)
    return Checkpoint(ts=pd.Timestamp(2026, 6, day, 12), features=features)


def test_an_example_class_counts_as_a_base_scorer():
    # It matches by shape, so a model doesn't have to inherit from BaseScorer.
    assert isinstance(ShareOfLargest(), BaseScorer)


def test_a_class_without_score_does_not_count():
    class NoScore:
        name = "rules"

        def fit(self, train, val): ...

    assert not isinstance(NoScore(), BaseScorer)


def test_a_scorer_gives_every_account_one_score():
    scorer = ShareOfLargest()
    scorer.fit([checkpoint(1, [2.0, 8.0])], val=[])
    cp = checkpoint(2, [4.0, 10.0, 0.0])
    scores = scorer.score(cp)
    assert scores.index.equals(cp.features.index)
    assert scores.tolist() == [0.5, 1.0, 0.0]
