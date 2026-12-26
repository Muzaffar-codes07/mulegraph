"""A small made-up world for the model tests, so they don't need the simulator."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from mulegraph import io
from mulegraph.eval.split import split_rings
from mulegraph.features import account_features
from mulegraph.features.graph import snapshot
from mulegraph.models.base import Checkpoint
from mulegraph.truth import ACCOUNTS_TRUTH

START = pd.Timestamp("2026-06-01")
DAYS = 12
PEOPLE = 240
GROUPS = 8  # of mules, and as many of shops


@dataclass(frozen=True)
class World:
    train: list[Checkpoint]  # days 1-6
    val: list[Checkpoint]  # days 7-8
    test: list[Checkpoint]  # days 9-12, with only the mules of rings never seen in training


def _payments(
    rng: np.random.Generator, names: np.ndarray, first_day: list[int]
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Everyday payments, mule rings, and shops that look like the head of a ring.

    A ring: someone pays the head, who sends it on to three helpers within the hour, who
    withdraw it as cash. A shop does the same with three suppliers, but they keep the money.
    So a head and a shop have the same numbers of their own. Only their surroundings differ.
    """
    groups = len(first_day) // 2
    rows = []
    contacts = rng.integers(0, PEOPLE, (PEOPLE, 6))
    for day in range(DAYS):
        for person in np.repeat(np.arange(PEOPLE), rng.poisson(2, PEOPLE)):
            other = rng.choice(contacts[person])
            if other != person:
                rows.append((day + rng.uniform(0.3, 0.95), person, other, rng.integers(100, 5_000)))

    members = rng.permutation(PEOPLE)[: 2 * groups * 4].reshape(2 * groups, 4)
    payers = np.setdiff1d(np.arange(PEOPLE), members)
    mules = {}
    for group, (head, *helpers) in enumerate(members):
        ring = group < groups
        for day in range(first_day[group], DAYS):
            if day > first_day[group] and rng.random() > 0.6:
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


def _accounts(rng: np.random.Generator) -> pd.DataFrame:
    names = [f"A{i:06d}" for i in range(PEOPLE)] + ["CASH_A", "CASH_B"]
    return pd.DataFrame(
        {
            "account_id": names,
            "bank_id": [*rng.choice(["A", "B"], PEOPLE), "A", "B"],
            "opened_at": START - pd.to_timedelta(rng.integers(30, 1_500, len(names)), unit="D"),
            "initial_balance_paise": 10_000_000,
        }
    )


@pytest.fixture(scope="session")
def world() -> World:
    rng = np.random.default_rng(1)
    accounts = _accounts(rng)
    # A new ring starts on each of the first four days.
    first_day = [group % 4 for group in range(2 * GROUPS)]
    payments, truth = _payments(rng, accounts["account_id"].to_numpy(), first_day)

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


@pytest.fixture(scope="session")
def dataset(tmp_path_factory) -> Path:
    """The same kind of world, written to a folder as the simulator would.

    Each part of the days also has mules from the rings of the other parts. So a ring that is
    used where it shouldn't be changes the labels or the results.
    """
    folder = tmp_path_factory.mktemp("data") / "level3_seed42"
    rng = np.random.default_rng(1)
    accounts = _accounts(rng)
    rings = [f"R{i:03d}" for i in range(14)]
    parts = split_rings(pd.DataFrame({"ring_id": rings}), seed=42)
    # The day each ring starts, counted from 0. Validation starts on day 6 and the test on day 8.
    starts = {"train": [0, 1, 2, 3, 0, 1, 6, 8], "validation": [2, 6], "test": [2, 6, 8, 9]}
    start = {
        ring: day
        for part in parts
        for ring, day in zip(sorted(parts[part]), starts[part], strict=True)
    }
    first_day = [start[ring] for ring in rings] + [i % 4 for i in range(len(rings))]
    payments, mules = _payments(rng, accounts["account_id"].to_numpy(), first_day)

    bank = accounts.set_index("account_id")["bank_id"]
    payments = payments.sort_values("ts", ignore_index=True).assign(
        txn_id=lambda p: p.index + 1,
        channel="P2P",
        src_bank=lambda p: p["src_account"].map(bank),
        dst_bank=lambda p: p["dst_account"].map(bank),
    )
    mule = mules.reindex(accounts["account_id"]).reset_index(drop=True)
    is_mule, since = mule["ring"].notna(), mule["since"].dt.round("s")
    truth = pd.DataFrame(
        {
            "account_id": accounts["account_id"],
            "role": np.where(is_mule, "mule_l1", "normal"),
            "ring_id": [rings[int(ring)] if ring >= 0 else None for ring in mule["ring"]],
            "recruited_at": since,
            "first_scam_in_at": since,
        }
    )
    io.write_table(accounts.assign(persona="student"), folder, io.ACCOUNTS)
    io.write_table(payments, folder, io.PAYMENTS)
    io.write_table(truth, folder, ACCOUNTS_TRUTH)
    complaints = {f.name: pd.Series(dtype=f.type.to_pandas_dtype()) for f in io.COMPLAINTS.schema}
    io.write_table(pd.DataFrame(complaints), folder, io.COMPLAINTS)
    end = START + pd.Timedelta(days=DAYS)
    io.Meta(3, 42, str(START), str(end), len(accounts), len(payments), len(rings), "abc1234").write(
        folder
    )
    return folder
