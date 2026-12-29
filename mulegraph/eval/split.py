"""What each part of the data may use, so that no model is tested on a gang it trained on.

The data is split twice: by day, and by ring (one gang and its accounts). A ring belongs to the
part in which it starts, so the test is about gangs that appear after the training ended. No two
parts share a ring. If they did, a model that only remembers the accounts it was shown would
look good.
"""

import pandas as pd

from mulegraph.days import N_DAYS, day_bounds, day_of
from mulegraph.eval.labels import MULE_ROLES

PARTS = ("train", "validation", "test")


def split_days(n_days: int = N_DAYS) -> dict[str, range]:
    """Days 1-24, 25-30 and 31-45, or the same proportions of a dataset of another length."""
    train_end, validation_end = round(n_days * 24 / 45), round(n_days * 30 / 45)
    if not 0 < train_end < validation_end < n_days:
        raise ValueError(f"{n_days} days are too few to split into {', '.join(PARTS)}")
    return {
        "train": range(1, train_end + 1),
        "validation": range(train_end + 1, validation_end + 1),
        "test": range(validation_end + 1, n_days + 1),
    }


def times(part: str, n_days: int = N_DAYS, every: str = "h") -> pd.DatetimeIndex:
    """The checkpoints of a part. A day includes the midnight at its end, not at its start."""
    days = split_days(n_days)[part]
    start, _ = day_bounds(days[0], n_days)
    _, end = day_bounds(days[-1], n_days)
    return pd.date_range(start, end, freq=every)[1:]


def split_rings(accounts_truth: pd.DataFrame, n_days: int = N_DAYS) -> dict[str, set[str]]:
    """The rings of each part: those that first receive scam money on its days.

    A ring that never received any is in no part.
    """
    starts = accounts_truth.groupby("ring_id")["first_scam_in_at"].min().dropna()
    start_day = starts.map(lambda ts: day_of(ts, n_days))
    found = {}
    for part, days in split_days(n_days).items():
        found[part] = set(start_day.index[start_day.isin(days)])
        if not found[part]:
            raise ValueError(f"no ring starts in the {part} days ({days[0]}-{days[-1]})")
    return found


def left_out(accounts_truth: pd.DataFrame, part: str, n_days: int = N_DAYS) -> set[str]:
    """Accounts to take out of the labels in one part. Accounts in no ring always stay."""
    _check(part)
    ring = accounts_truth["ring_id"]
    drop = ring.notna() & ~ring.isin(split_rings(accounts_truth, n_days)[part])
    return set(accounts_truth.loc[drop, "account_id"])


def from_earlier_parts(accounts_truth: pd.DataFrame, part: str, n_days: int = N_DAYS) -> set[str]:
    """Accounts of the rings that started before the days of this part."""
    _check(part)
    rings = split_rings(accounts_truth, n_days)
    earlier = set().union(*(rings[name] for name in PARTS[: PARTS.index(part)]))
    return set(accounts_truth.loc[accounts_truth["ring_id"].isin(earlier), "account_id"])


def new_mules(accounts_truth: pd.DataFrame, part: str, n_days: int = N_DAYS) -> pd.Series:
    """When each mule got its first scam money, indexed by account_id.

    Only mules of this part's rings that got it on the days of this part.
    """
    hours = times(part, n_days)
    first = accounts_truth["first_scam_in_at"]
    mules = accounts_truth[
        accounts_truth["role"].isin(MULE_ROLES)
        & ~accounts_truth["account_id"].isin(left_out(accounts_truth, part, n_days))
        & (first > hours[0].floor("D"))
        & (first <= hours[-1])
    ]
    return mules.set_index("account_id")["first_scam_in_at"]


def _check(part: str) -> None:
    if part not in PARTS:
        raise ValueError(f"part must be one of {PARTS}, not {part!r}")
