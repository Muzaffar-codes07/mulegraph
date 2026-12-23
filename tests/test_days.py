import pandas as pd
import pytest

from mulegraph.days import day_bounds, day_of


@pytest.mark.parametrize(
    ("day", "start", "end"),
    [
        (1, "2026-06-01", "2026-06-02"),
        (34, "2026-07-04", "2026-07-05"),
        (45, "2026-07-15", "2026-07-16"),
    ],
)
def test_a_day_runs_from_one_midnight_to_the_next(day, start, end):
    assert day_bounds(day) == (pd.Timestamp(start), pd.Timestamp(end))


@pytest.mark.parametrize(
    ("ts", "day"),
    [
        ("2026-06-01 00:00:00.000001", 1),
        ("2026-06-01 09:30", 1),
        ("2026-07-04 12:00", 34),
        ("2026-07-15 23:59:59.999999", 45),
    ],
)
def test_a_time_gives_its_day_number(ts, day):
    assert day_of(pd.Timestamp(ts)) == day


@pytest.mark.parametrize(("ts", "day"), [("2026-06-02", 1), ("2026-07-05", 34), ("2026-07-16", 45)])
def test_a_midnight_checkpoint_belongs_to_the_day_that_just_ended(ts, day):
    assert day_of(pd.Timestamp(ts)) == day


@pytest.mark.parametrize("day", [0, 46])
def test_a_day_outside_the_dataset_is_rejected(day):
    with pytest.raises(ValueError, match=f"day {day} is outside this dataset, which has days 1–45"):
        day_bounds(day)


@pytest.mark.parametrize("ts", ["2026-06-01 00:00", "2026-07-16 00:00:00.000001"])
def test_a_time_outside_the_dataset_is_rejected(ts):
    with pytest.raises(ValueError, match="outside this dataset"):
        day_of(pd.Timestamp(ts))


def test_a_shorter_dataset_ends_sooner():
    assert day_of(pd.Timestamp("2026-06-11"), n_days=10) == 10
    with pytest.raises(ValueError, match="days 1–10"):
        day_bounds(11, n_days=10)
