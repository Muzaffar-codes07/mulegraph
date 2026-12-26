import pandas as pd
import pytest

from mulegraph.eval.split import PARTS, left_out, split_days, split_rings


def truth(n_rings: int) -> pd.DataFrame:
    """Three accounts in every ring, and ten accounts that belong to none."""
    rings = [f"R{i:03d}" for i in range(n_rings) for _ in range(3)] + [None] * 10
    ids = [f"A{i:06d}" for i in range(len(rings))]
    return pd.DataFrame({"account_id": ids, "ring_id": rings})


def rings_used(accounts: pd.DataFrame, part: str, seed: int) -> set[str]:
    kept = accounts[~accounts["account_id"].isin(left_out(accounts, part, seed))]
    return set(kept["ring_id"].dropna())


@pytest.mark.parametrize("seed", range(5))
def test_ring_split_disjoint(seed):
    accounts = truth(70)
    train, validation, test = (rings_used(accounts, part, seed) for part in PARTS)
    assert not (train & validation or train & test or validation & test)
    # 55%, 15% and 30%, where half a ring is rounded to an even number.
    assert (len(train), len(validation), len(test)) == (39, 10, 21)


@pytest.mark.parametrize("part", ["train", "validation", "test"])
def test_accounts_outside_any_ring_are_never_left_out(part):
    accounts = truth(10)
    outside = set(accounts.loc[accounts["ring_id"].isna(), "account_id"])
    assert not outside & left_out(accounts, part, seed=42)


def test_the_same_seed_gives_the_same_split():
    accounts = truth(70)
    shuffled = accounts.sample(frac=1, random_state=1)
    assert split_rings(accounts, 42) == split_rings(shuffled, 42)
    assert split_rings(accounts, 42) != split_rings(accounts, 43)


def test_three_rings_give_one_to_each_part():
    assert [len(rings) for rings in split_rings(truth(3), seed=42).values()] == [1, 1, 1]


def test_two_rings_are_too_few():
    with pytest.raises(ValueError, match="at least 3 rings"):
        split_rings(truth(2), seed=42)


def test_an_unknown_part_is_rejected():
    with pytest.raises(ValueError, match="val"):
        left_out(truth(10), "val", seed=42)


@pytest.mark.parametrize(
    ("n_days", "train", "validation", "test"),
    [
        (45, (1, 24), (25, 30), (31, 45)),
        (30, (1, 16), (17, 20), (21, 30)),
        (60, (1, 32), (33, 40), (41, 60)),
        (14, (1, 7), (8, 9), (10, 14)),
    ],
)
def test_days_are_split_in_proportion(n_days, train, validation, test):
    days = split_days(n_days)
    assert {part: (d[0], d[-1]) for part, d in days.items()} == {
        "train": train,
        "validation": validation,
        "test": test,
    }


def test_too_few_days_to_split_is_rejected():
    with pytest.raises(ValueError, match="5 days"):
        split_days(5)
