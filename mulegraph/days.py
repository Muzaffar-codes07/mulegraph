"""The one rule for day numbers, used by the models, the API and the report.

Day 1 is 1 June 2026. A day starts just after midnight and includes the next midnight,
so a 00:00 checkpoint belongs to the day that just ended.
"""

import pandas as pd

DAY_1 = pd.Timestamp("2026-06-01")
ONE_DAY = pd.Timedelta(days=1)
N_DAYS = 45


def day_bounds(day: int, n_days: int = N_DAYS) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Start and end of a day. A time belongs to it when start < time <= end."""
    _check(day, n_days)
    start = DAY_1 + (day - 1) * ONE_DAY
    return start, start + ONE_DAY


def day_of(ts: pd.Timestamp, n_days: int = N_DAYS) -> int:
    """The day number a time belongs to."""
    day = (ts.ceil("D") - DAY_1).days
    _check(day, n_days)
    return day


def _check(day: int, n_days: int) -> None:
    if not 1 <= day <= n_days:
        raise ValueError(f"day {day} is outside this dataset, which has days 1–{n_days}")
