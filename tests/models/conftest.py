"""A small planted world for model tests: normal payments plus mule rings with known labels.

It stands in for the simulator so model tests run in CI without it. Mules keep their
normal activity (camouflage) and are positive only after their first scam-money receipt,
as in the 04 TRD labels.
"""

import numpy as np
import pandas as pd
import pytest

from mulegraph.features import account_features, snapshot
from mulegraph.models.base import Checkpoint

START = pd.Timestamp("2026-06-01")
DAYS = 12
BANKS = list("ABCDEFGH")


def planted_world(seed: int = 7, n_normal: int = 300, n_rings: int = 8) -> dict:
    rng = np.random.default_rng(seed)
    ids = np.array([f"A{i:06d}" for i in range(1, n_normal + 1)])
    bank = rng.choice(BANKS, n_normal)
    opened = START - pd.to_timedelta(rng.integers(30, 1500, n_normal), unit="D")
    accounts = pd.DataFrame(
        {
            "account_id": list(ids) + [f"CASH_{b}" for b in BANKS],
            "bank_id": list(bank) + BANKS,
            "persona": list(rng.choice(["student", "salaried", "elderly"], n_normal))
            + ["cash_sink"] * len(BANKS),
            "opened_at": list(opened) + [pd.Timestamp("2020-01-01")] * len(BANKS),
            "initial_balance_paise": list(rng.integers(10_000, 50_000, n_normal) * 100)
            + [0] * len(BANKS),
        }
    )
    accounts["opened_at"] = accounts["opened_at"].astype("datetime64[us]")

    # Normal life: each account pays a few regular contacts during the day.
    contacts = rng.integers(0, n_normal, (n_normal, 6))
    counts = rng.poisson(2.0, (DAYS, n_normal))
    day = np.repeat(np.arange(DAYS), counts.sum(axis=1))
    src = np.concatenate([np.repeat(np.arange(n_normal), c) for c in counts])
    dst = contacts[src, rng.integers(0, 6, len(src))]
    keep = src != dst
    hours = rng.uniform(7, 23, len(src))
    rows = pd.DataFrame(
        {
            "ts": START + pd.to_timedelta(day, unit="D") + pd.to_timedelta(hours, unit="h"),
            "src_account": ids[src],
            "dst_account": ids[dst],
            "amount_paise": rng.integers(100, 5_000, len(src)) * 100,
        }
    )[keep]

    # Rings: a victim pays L1, L1 splits to three L2s within the hour, L2s cash out.
    mule_since: dict[str, pd.Timestamp] = {}
    members = rng.permutation(n_normal)[: n_rings * 4].reshape(n_rings, 4)
    mule_set = set(ids[members.ravel()])
    victims = np.array([a for a in ids if a not in mule_set])
    scam = []
    for ring in members:
        l1, l2s = ids[ring[0]], ids[ring[1:]]
        for d in range(int(rng.integers(1, DAYS - 1)), DAYS):
            if rng.random() > 0.6:
                continue
            t0 = START + pd.Timedelta(days=d, hours=float(rng.uniform(9, 20)))
            amount = int(rng.integers(50_000, 200_000)) * 100
            scam.append((t0, rng.choice(victims), l1, amount))
            mule_since.setdefault(l1, t0)
            for l2 in l2s:
                t1 = t0 + pd.Timedelta(minutes=float(rng.uniform(10, 60)))
                t2 = t1 + pd.Timedelta(hours=float(rng.uniform(1, 3)))
                cash = f"CASH_{bank[ids == l2][0]}"
                scam += [(t1, l1, l2, amount // 3), (t2, l2, cash, amount // 3)]
                mule_since.setdefault(l2, t1)
    scam = pd.DataFrame(scam, columns=["ts", "src_account", "dst_account", "amount_paise"])

    p = pd.concat([rows, scam], ignore_index=True)
    p = p[p["ts"] < START + pd.Timedelta(days=DAYS)].sort_values("ts", ignore_index=True)
    bank_of = accounts.set_index("account_id")["bank_id"]
    payments = pd.DataFrame(
        {
            "txn_id": np.arange(1, len(p) + 1, dtype="int64"),
            "ts": p["ts"].astype("datetime64[us]"),
            "src_account": p["src_account"],
            "dst_account": p["dst_account"],
            "amount_paise": p["amount_paise"].astype("int64"),
            "channel": np.where(p["dst_account"].str.startswith("CASH_"), "ATM_CASHOUT", "P2P"),
            "src_bank": bank_of.reindex(p["src_account"]).to_numpy(),
            "dst_bank": bank_of.reindex(p["dst_account"]).to_numpy(),
        }
    )
    return {"accounts": accounts, "payments": payments, "mule_since": mule_since}


def labels_at(world: dict, ids: pd.Index, c: pd.Timestamp) -> pd.Series:
    """1 after an account's first scam receipt, 0 for non-mules, left out before recruitment."""
    since = pd.Series(world["mule_since"]).reindex(ids)
    y = pd.Series(np.where(since.notna(), 1.0, 0.0), index=ids)
    return y[since.isna() | (since <= c)]


def checkpoints(world: dict, every_hours: int = 6) -> list[Checkpoint]:
    out = []
    times = pd.date_range(
        START + pd.Timedelta(days=1), periods=(DAYS - 1) * 24 // every_hours, freq=f"{every_hours}h"
    )
    for c in times:
        feats = account_features(world["payments"], world["accounts"], c)
        graph = snapshot(world["payments"], world["accounts"], c)
        out.append(Checkpoint(c, feats, graph, labels_at(world, feats.index, c)))
    return out


def by_day(cps: list[Checkpoint], first: int, last: int) -> list[Checkpoint]:
    """Checkpoints in days first..last of the data, counting the first day as 1."""
    lo, hi = START + pd.Timedelta(days=first - 1), START + pd.Timedelta(days=last)
    return [cp for cp in cps if lo < cp.ts <= hi]


@pytest.fixture(scope="session")
def world() -> dict:
    return planted_world()


@pytest.fixture(scope="session")
def cps(world) -> list[Checkpoint]:
    return checkpoints(world)
