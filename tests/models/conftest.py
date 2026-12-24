"""A small made-up world for the model tests, so they don't need the simulator."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
import pytest

from mulegraph.features import account_features
from mulegraph.features.graph import snapshot
from mulegraph.models.base import Checkpoint

START = pd.Timestamp("2026-06-01")
DAYS = 12
PEOPLE = 240
GROUPS = 8  # of mules, and as many of shops


@dataclass(frozen=True)
class World:
    train: list[Checkpoint]  # days 1-6
    val: list[Checkpoint]  # days 7-8
    test: list[Checkpoint]  # days 9-12, with only the mules of rings never seen in training


def _payments(rng: np.random.Generator, names: np.ndarray) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Everyday payments, mule rings, and shops that look like the head of a ring.

    A ring: someone pays the head, who sends it on to three helpers within the hour, who
    withdraw it as cash. A shop does the same with three suppliers, but they keep the money.
    So a head and a shop have the same numbers of their own. Only their surroundings differ.
    """
    rows = []
    contacts = rng.integers(0, PEOPLE, (PEOPLE, 6))
    for day in range(DAYS):
        for person in np.repeat(np.arange(PEOPLE), rng.poisson(2, PEOPLE)):
            other = rng.choice(contacts[person])
            if other != person:
                rows.append((day + rng.uniform(0.3, 0.95), person, other, rng.integers(100, 5_000)))

    members = rng.permutation(PEOPLE)[: 2 * GROUPS * 4].reshape(2 * GROUPS, 4)
    payers = np.setdiff1d(np.arange(PEOPLE), members)
    mules = {}
    for group, (head, *helpers) in enumerate(members):
        ring = group < GROUPS
        for day in range(group % 4, DAYS):  # a new one starts on each of the first four days
            if day > group % 4 and rng.random() > 0.6:
                continue
            paid = day + rng.uniform(0.4, 0.75)
            amount = rng.integers(20_000, 60_000)
            rows.append((paid, rng.choice(payers), head, amount))
            if ring:
                mules.setdefault(head, (group, paid))
            for helper in helpers:
                sent = paid + rng.uniform(0.01, 0.04)
                rows.append((sent, head, helper, amount // 3))
                if ring:
                    mules.setdefault(helper, (group, sent))
                    cash = PEOPLE + helper % 2
                    rows.append((sent + rng.uniform(0.02, 0.1), helper, cash, amount // 3))

    payments = pd.DataFrame(rows, columns=["day", "src", "dst", "rupees"])
    payments = pd.DataFrame(
        {
            "ts": START + pd.to_timedelta(payments["day"], unit="D").dt.round("s"),
            "src_account": names[payments["src"]],
            "dst_account": names[payments["dst"]],
            "amount_paise": payments["rupees"].astype("int64") * 100,
        }
    )
    truth = pd.DataFrame.from_dict(mules, orient="index", columns=["ring", "since"])
    truth["since"] = START + pd.to_timedelta(truth["since"], unit="D")
    return payments, truth.set_index(names[truth.index])


@pytest.fixture(scope="session")
def world() -> World:
    rng = np.random.default_rng(1)
    names = np.array([f"A{i:06d}" for i in range(PEOPLE)] + ["CASH_A", "CASH_B"])
    accounts = pd.DataFrame(
        {
            "account_id": names,
            "bank_id": [*rng.choice(["A", "B"], PEOPLE), "A", "B"],
            "opened_at": START - pd.to_timedelta(rng.integers(30, 1_500, len(names)), unit="D"),
            "initial_balance_paise": 10_000_000,
        }
    )
    payments, truth = _payments(rng, names)

    def checkpoints(first_day: int, last_day: int, rings: range) -> list[Checkpoint]:
        found = []
        start = START + pd.Timedelta(days=first_day - 1)
        for ts in pd.date_range(start, START + pd.Timedelta(days=last_day), freq="6h")[1:]:
            features = account_features(payments, accounts, ts)
            mule = truth.reindex(features.index)
            counts = mule["ring"].isna() | (mule["ring"].isin(rings) & (mule["since"] <= ts))
            labels = mule["ring"].notna()[counts].astype("int64")
            found.append(Checkpoint(ts, features, snapshot(payments, accounts, ts), labels))
        return found

    known, unseen = range(GROUPS // 2), range(GROUPS // 2, GROUPS)
    return World(checkpoints(1, 6, known), checkpoints(7, 8, known), checkpoints(9, 12, unseen))
