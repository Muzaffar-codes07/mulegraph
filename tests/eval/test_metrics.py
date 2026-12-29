import numpy as np
import pandas as pd
import pytest

from mulegraph.days import DAY_1
from mulegraph.eval.metrics import caught_within, first_alerts
from mulegraph.queue import alerted_before, queue_at


def at(day: int, hour: int) -> pd.Timestamp:
    return DAY_1 + pd.Timedelta(days=day - 1, hours=hour)


def table(*rows: tuple) -> pd.DataFrame:
    """Scores from (day, hour, {account: score})."""
    return pd.DataFrame(
        [(name, at(day, hour), score) for day, hour, all_ in rows for name, score in all_.items()],
        columns=["account_id", "checkpoint_ts", "score"],
    )


def test_an_alert_counts_from_the_first_hour_in_the_queue():
    scores = table(
        (1, 1, {"A": 0.9, "B": 0.5, "C": 0.1}),
        (1, 2, {"A": 0.9, "B": 0.5, "C": 0.7}),  # C pushes B out of a queue of two
        (2, 1, {"A": 0.9, "B": 0.6, "C": 0.8}),  # A and C were in yesterday's final queue
    )
    alerts = first_alerts(scores, budget=2)
    assert alerts.to_dict() == {"A": at(1, 1), "B": at(1, 1), "C": at(1, 2)}


def test_yesterdays_queue_leaves_room_for_others():
    same = {"A": 0.9, "B": 0.5, "C": 0.1}
    scores = table((1, 24, same), (2, 1, same), (3, 1, same))
    alerts = first_alerts(scores, budget=1)
    assert alerts.to_dict() == {"A": at(1, 24), "B": at(2, 1), "C": at(3, 1)}


@pytest.mark.parametrize("budget", [1, 3, 9])  # with 9, everyone is alerted before the end
@pytest.mark.parametrize("n_scores", [2, 5, 1_000])  # with 2, most accounts have equal scores
def test_alerts_follow_the_shared_queue_rule(budget, n_scores):
    rng = np.random.default_rng(n_scores)
    names = [f"A{i:02}" for i in range(25)]
    hours = [(day, hour) for day in (3, 4, 5, 6) for hour in (6, 12, 18, 24)]
    rows = [
        (*when, dict(zip(names, rng.integers(0, n_scores, 25) / n_scores, strict=True)))
        for when in hours
    ]
    scores = table(*rows).sample(frac=1, random_state=1)
    expected: dict = {}
    for ts in sorted(scores["checkpoint_ts"].unique()):
        alerted = alerted_before(ts, scores, budget)
        for name in queue_at(ts, scores, alerted, set(), budget).index:
            expected.setdefault(name, ts)
    assert first_alerts(scores, budget).to_dict() == expected


FIRST_MONEY = pd.Series({"FAST": at(1, 5), "SLOW": at(1, 5), "NEVER": at(1, 5)})


def test_caught_within_24_hours():
    alerts = pd.Series({"FAST": at(2, 5), "SLOW": at(2, 6), "INNOCENT": at(1, 1)})
    assert caught_within(alerts, FIRST_MONEY, end=at(5, 0)) == pytest.approx(1 / 3)


def test_a_mule_alerted_before_its_first_scam_money_is_not_counted():
    alerts = pd.Series({"FAST": at(1, 5), "SLOW": at(1, 4)})  # FAST at that very moment
    assert caught_within(alerts, FIRST_MONEY, end=at(5, 0)) == pytest.approx(1 / 2)


def test_a_mule_without_a_full_24_hours_left_is_not_counted():
    late = pd.concat([FIRST_MONEY, pd.Series({"LATE": at(4, 1)})])
    alerts = pd.Series({"FAST": at(1, 6), "LATE": at(4, 2)})
    assert caught_within(alerts, late, end=at(5, 0)) == pytest.approx(1 / 3)
    assert caught_within(alerts, late, end=at(5, 1)) == pytest.approx(2 / 4)


def test_no_mule_to_count_gives_an_empty_result():
    assert pd.isna(caught_within(FIRST_MONEY, FIRST_MONEY, end=at(1, 6)))
