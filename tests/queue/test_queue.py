import pandas as pd
import pytest

from mulegraph.queue import alerted_before, queue_at

NOBODY: set[str] = set()


def scores(*rows: tuple[str, str, float]) -> pd.DataFrame:
    """Scores from (time in June 2026, account, score)."""
    table = pd.DataFrame(rows, columns=["checkpoint_ts", "account_id", "score"])
    return table.assign(checkpoint_ts=pd.to_datetime("2026-06-" + table["checkpoint_ts"]))


def at(time: str) -> pd.Timestamp:
    return pd.Timestamp(f"2026-06-{time}")


def test_queue_rule():
    """50 accounts, best first, without those already alerted, frozen or cleared."""
    ranked = [f"A{i:06d}" for i in range(60)]
    table = scores(*[("01 10:00", a, 1 - i / 100) for i, a in enumerate(ranked)])
    queue = queue_at(at("01 10:00"), table, {ranked[0], ranked[3]}, {ranked[5]})
    assert queue.index.tolist() == [ranked[1], ranked[2], ranked[4], *ranked[6:53]]
    assert queue.iloc[0] == 0.99


def test_the_highest_score_so_far_today_counts():
    table = scores(
        ("01 09:00", "A000001", 0.9),
        ("01 10:00", "A000001", 0.1),
        ("01 10:00", "A000002", 0.5),
        ("01 11:00", "A000002", 1.0),  # after the checkpoint
    )
    queue = queue_at(at("01 10:00"), table, NOBODY, NOBODY)
    assert queue.to_dict() == {"A000001": 0.9, "A000002": 0.5}


def test_the_midnight_checkpoint_returns_the_full_days_queue():
    table = scores(
        ("02 00:00", "A000001", 0.9),  # closes day 1
        ("02 01:00", "A000002", 0.4),
        ("02 23:00", "A000003", 0.8),
        ("03 00:00", "A000004", 0.6),
    )
    queue = queue_at(at("03 00:00"), table, NOBODY, NOBODY)
    assert queue.index.tolist() == ["A000003", "A000004", "A000002"]


def test_equal_scores_go_to_the_lower_account_id():
    ids = ["A000003", "A000001", "A000004", "A000002"]
    table = scores(*[("01 10:00", a, 0.5) for a in ids])
    queue = queue_at(at("01 10:00"), table, NOBODY, NOBODY, budget=3)
    assert queue.index.tolist() == ["A000001", "A000002", "A000003"]


def test_no_scores_yet_today_gives_an_empty_queue():
    table = scores(("01 10:00", "A000001", 0.5))
    assert queue_at(at("02 01:00"), table, NOBODY, NOBODY).empty


def test_scores_of_two_models_at_once_are_rejected():
    table = scores(("01 10:00", "A000001", 0.5), ("01 10:00", "A000001", 0.7))
    with pytest.raises(ValueError, match="one model"):
        queue_at(at("01 10:00"), table.assign(model=["rules", "mulegraph"]), NOBODY, NOBODY)
    queue = queue_at(at("01 10:00"), table.assign(model="rules"), NOBODY, NOBODY)
    assert queue.to_dict() == {"A000001": 0.7}


THREE_DAYS = scores(
    ("01 10:00", "A000001", 0.9),
    ("01 10:00", "A000002", 0.8),
    ("02 10:00", "A000001", 0.9),
    ("02 10:00", "A000002", 0.7),
    ("02 10:00", "A000003", 0.6),
    ("03 10:00", "A000003", 0.5),
)


@pytest.mark.parametrize(
    ("checkpoint", "alerted"),
    [
        ("01 10:00", set()),
        ("02 00:00", set()),  # still day 1
        ("02 01:00", {"A000001"}),
        ("03 01:00", {"A000001", "A000002"}),  # A000001 gave its place away on day 2
        ("04 01:00", {"A000001", "A000002", "A000003"}),
    ],
)
def test_alerted_before_collects_the_final_queue_of_each_earlier_day(checkpoint, alerted):
    assert alerted_before(at(checkpoint), THREE_DAYS, budget=1) == alerted


def test_a_day_has_50_places_unless_told_otherwise():
    ranked = [f"A{i:06d}" for i in range(60)]
    table = scores(*[("01 10:00", a, 1 - i / 100) for i, a in enumerate(ranked)])
    assert queue_at(at("01 10:00"), table, NOBODY, NOBODY).index.tolist() == ranked[:50]
    assert alerted_before(at("02 10:00"), table) == set(ranked[:50])


def test_freezing_an_account_does_not_hide_the_next_one():
    """A000002 was never shown on day 1, so freezing A000001 must not make it look alerted."""
    now = at("02 10:00")
    alerted = alerted_before(now, THREE_DAYS, budget=1)
    queue = queue_at(now, THREE_DAYS, alerted, closed={"A000001"}, budget=1)
    assert queue.index.tolist() == ["A000002"]


def test_scores_that_start_later_in_the_dataset():
    table = scores(("20 10:00", "A000001", 0.9), ("21 10:00", "A000002", 0.8))
    assert alerted_before(at("21 10:00"), table) == {"A000001"}
