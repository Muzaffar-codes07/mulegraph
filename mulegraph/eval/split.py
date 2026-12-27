"""What each part of the data may use, so that no model is tested on a gang it trained on.

The data is split twice: by day, and by ring (one gang and its accounts). Each part has its
own rings. If validation shared them with training, a model that only remembers the accounts
it was shown would look good there, and we would tune towards it.
"""

import numpy as np
import pandas as pd

from mulegraph.days import N_DAYS

PARTS = ("train", "validation", "test")
VALIDATION_SHARE, TEST_SHARE = 0.15, 0.3  # of the rings. The rest is for training.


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


def split_rings(accounts_truth: pd.DataFrame, seed: int) -> dict[str, set[str]]:
    """The rings of each part. The same seed always gives the same ones."""
    rings = sorted(accounts_truth["ring_id"].dropna().unique())
    if len(rings) < len(PARTS):
        raise ValueError(f"need at least {len(PARTS)} rings to split, found {len(rings)}")
    n_test = max(1, round(TEST_SHARE * len(rings)))
    n_validation = max(1, round(VALIDATION_SHARE * len(rings)))
    shuffled = np.random.default_rng(seed).permutation(rings).tolist()
    return {
        "train": set(shuffled[n_test + n_validation :]),
        "validation": set(shuffled[n_test : n_test + n_validation]),
        "test": set(shuffled[:n_test]),
    }


def left_out(accounts_truth: pd.DataFrame, part: str, seed: int) -> set[str]:
    """Accounts to take out of the labels in one part. Accounts in no ring always stay."""
    if part not in PARTS:
        raise ValueError(f"part must be one of {PARTS}, not {part!r}")
    ring = accounts_truth["ring_id"]
    drop = ring.notna() & ~ring.isin(split_rings(accounts_truth, seed)[part])
    return set(accounts_truth.loc[drop, "account_id"])
