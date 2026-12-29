import pandas as pd
import pytest

from mulegraph.days import DAY_1
from mulegraph.eval.split import (
    PARTS,
    from_earlier_parts,
    left_out,
    new_mules,
    split_days,
    split_rings,
)


def truth(first_days: list[float]) -> pd.DataFrame:
    """Three mules in every ring, and ten accounts that belong to none.

    first_days: when each ring first receives scam money, in days since day 1 began. Its other
    two mules get theirs one and two days later.
    """
    rings = [f"R{i:03d}" for i in range(len(first_days)) for _ in range(3)] + [None] * 10
    days = [day + later for day in first_days for later in (0, 1, 2)] + [None] * 10
    return pd.DataFrame(
        {
            "account_id": [f"A{i:06d}" for i in range(len(rings))],
            "ring_id": rings,
            "first_scam_in_at": DAY_1 + pd.to_timedelta(pd.Series(days, dtype=float), unit="D"),
        }
    )


def test_ring_split_disjoint():
    """A ring belongs to the part in which it starts, even if some of its mules start later."""
    accounts = truth([0.5, 23.5, 24.5, 29.5, 30.5, 44.5, 10])
    assert split_rings(accounts) == {
        "train": {"R000", "R001", "R006"},
        "validation": {"R002", "R003"},
        "test": {"R004", "R005"},
    }
    for part, rings in split_rings(accounts).items():
        kept = accounts[~accounts["account_id"].isin(left_out(accounts, part))]
        assert set(kept["ring_id"].dropna()) == rings


def test_the_order_of_the_accounts_does_not_matter():
    accounts = truth([12.5, 27.5, 40.5])
    assert split_rings(accounts) == split_rings(accounts.iloc[::-1])


def test_midnight_belongs_to_the_day_that_just_ended():
    second = 1 / 86_400
    rings = split_rings(truth([24, 24 + second, 30, 30 + second]))
    assert rings == {"train": {"R000"}, "validation": {"R001", "R002"}, "test": {"R003"}}


def test_a_shorter_dataset_has_its_own_parts():
    """14 days are 7, 2 and 5."""
    rings = split_rings(truth([1.5, 8.5, 10.5]), n_days=14)
    assert rings == {"train": {"R000"}, "validation": {"R001"}, "test": {"R002"}}


@pytest.mark.parametrize("part", PARTS)
def test_accounts_outside_any_ring_are_never_left_out(part):
    accounts = truth([12.5, 27.5, 40.5])
    outside = set(accounts.loc[accounts["ring_id"].isna(), "account_id"])
    assert not outside & left_out(accounts, part)


@pytest.mark.parametrize("part", PARTS)
def test_a_ring_that_never_received_scam_money_is_in_no_part(part):
    accounts = truth([12.5, 27.5, 40.5, 1])
    idle = accounts["ring_id"] == "R003"
    accounts.loc[idle, "first_scam_in_at"] = pd.NaT
    assert set(accounts.loc[idle, "account_id"]) <= left_out(accounts, part)


@pytest.mark.parametrize(
    ("part", "earlier"),
    [("train", set()), ("validation", {"R000"}), ("test", {"R000", "R001"})],
)
def test_only_rings_of_earlier_parts_were_there_before(part, earlier):
    """The rings start in training, validation and the test. The last one never does."""
    accounts = truth([12.5, 27.5, 40.5, 1])
    accounts.loc[accounts["ring_id"] == "R003", "first_scam_in_at"] = pd.NaT
    expected = set(accounts.loc[accounts["ring_id"].isin(earlier), "account_id"])
    assert from_earlier_parts(accounts, part) == expected


def test_new_mules_got_their_first_scam_money_in_the_part():
    """The rings start on days 23, 25 and 40, and their other mules one and two days later."""
    accounts = truth([22.5, 24.5, 39.5]).assign(role="mule_l1")
    accounts.loc[accounts["ring_id"].isna(), "role"] = "normal"
    accounts.loc[2, "first_scam_in_at"] = at_the_end_of(day=26)  # but its ring is from before
    accounts.loc[3, "first_scam_in_at"] = at_the_end_of(day=24) + pd.Timedelta(seconds=1)
    accounts.loc[4, "first_scam_in_at"] = at_the_end_of(day=30)
    accounts.loc[5, "first_scam_in_at"] = at_the_end_of(day=30) + pd.Timedelta(seconds=1)
    accounts.loc[10, "first_scam_in_at"] = at_the_end_of(day=26)  # a victim is no mule
    found = new_mules(accounts, "validation")
    pd.testing.assert_series_equal(
        found, accounts.set_index("account_id")["first_scam_in_at"].iloc[[3, 4]]
    )


def at_the_end_of(day: int) -> pd.Timestamp:
    return DAY_1 + pd.Timedelta(days=day)


@pytest.mark.parametrize(
    ("first_days", "missing"),
    [([27.5, 40.5], "train"), ([12.5, 40.5], "validation"), ([12.5, 27.5], "test")],
)
def test_every_part_needs_a_ring(first_days, missing):
    with pytest.raises(ValueError, match=f"no ring starts in the {missing} days"):
        split_rings(truth(first_days))


def test_an_unknown_part_is_rejected():
    with pytest.raises(ValueError, match="val"):
        left_out(truth([12.5, 27.5, 40.5]), "val")
    with pytest.raises(ValueError, match="val"):
        from_earlier_parts(truth([12.5, 27.5, 40.5]), "val")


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
