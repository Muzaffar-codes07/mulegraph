"""The 18 numbers that describe how an account behaves, as defined in #104."""

import numpy as np
import pandas as pd

from mulegraph.io import FEATURE_COLUMNS

DAY = pd.Timedelta(days=1)
MINUTES_PER_DAY = 24 * 60
RUPEE = 100  # paise


def account_features(
    payments: pd.DataFrame, accounts: pd.DataFrame, checkpoint: pd.Timestamp
) -> pd.DataFrame:
    """One row per account active in the 7 days up to the checkpoint, indexed by account_id.

    Amounts are log1p of rupees, so np.expm1 gives the rupees back.
    dwell_median_min is empty for an account that sent nothing out after money came in.
    """
    # Nothing below this line reads `payments`, so no later payment can reach a feature.
    past = payments.loc[
        payments["ts"] <= checkpoint, ["ts", "src_account", "dst_account", "amount_paise"]
    ]
    ids = pd.Index(accounts["account_id"], name="account_id")
    n = len(ids)
    src, dst = _positions(ids, past["src_account"]), _positions(ids, past["dst_account"])

    # Each payment counts twice: once for the account it left and once for the one it reached.
    who, other = np.concatenate([src, dst]), np.concatenate([dst, src])
    came_in = np.repeat([False, True], len(past))
    rupees = np.tile(past["amount_paise"].to_numpy() / RUPEE, 2)
    age = np.tile(((checkpoint - past["ts"]) / DAY).to_numpy(), 2)  # in days
    day, week = age < 1, age < 7

    def count(rows: np.ndarray) -> np.ndarray:
        return np.bincount(who[rows], minlength=n)

    def total(rows: np.ndarray) -> np.ndarray:
        return np.bincount(who[rows], weights=rupees[rows], minlength=n)

    def pairs(rows: np.ndarray) -> np.ndarray:
        """Each (account, counterparty) once, as a single number."""
        return np.unique(who[rows] * n + other[rows])

    def pairs_per_account(found: np.ndarray) -> np.ndarray:
        return np.bincount(found // n, minlength=n)

    f = pd.DataFrame(index=ids, columns=list(FEATURE_COLUMNS), dtype="float64")
    in_24h, out_24h = total(day & came_in), total(day & ~came_in)
    f["in_count_24h"], f["out_count_24h"] = count(day & came_in), count(day & ~came_in)
    f["in_amt_24h"], f["out_amt_24h"] = np.log1p(in_24h), np.log1p(out_24h)
    f["in_amt_7d"] = np.log1p(total(week & came_in))
    f["out_amt_7d"] = np.log1p(total(week & ~came_in))
    f["pass_through_24h"] = out_24h / np.maximum(in_24h, 1)
    f["dwell_median_min"] = _dwell(who[week], age[week], came_in[week], n)

    before = came_in & (age >= 1) & (age < 31)
    f["new_senders_24h"] = pairs_per_account(np.setdiff1d(pairs(day & came_in), pairs(before)))
    known = pairs(week)
    n_known = pairs_per_account(known)
    f["uniq_cp_7d"] = n_known
    f["fan_in_7d"] = pairs_per_account(pairs(week & came_in))
    f["fan_out_7d"] = pairs_per_account(pairs(week & ~came_in))
    bank = pd.factorize(accounts["bank_id"])[0]
    elsewhere = known[bank[known // n] != bank[known % n]]
    f["cross_bank_share_7d"] = pairs_per_account(elsewhere) / np.maximum(n_known, 1)

    n_week = count(week)
    night = np.tile(past["ts"].dt.hour.to_numpy() < 5, 2)
    f["night_share_7d"] = count(week & night) / np.maximum(n_week, 1)
    f["round_share_7d"] = count(week & (rupees % 1_000 == 0)) / np.maximum(n_week, 1)

    opened = ((checkpoint - accounts["opened_at"]) / DAY).to_numpy()
    f["account_age_days"] = opened
    # An account is seen only since it opened, and only since the data starts.
    seen = np.clip(opened, 0, age.max(initial=0))
    f["dormant_days_before"] = _longest_gap(who, age, np.clip(seen, 7, 7 + 90))
    f["balance_ratio"] = _balance_ratio(
        accounts["initial_balance_paise"].to_numpy() / RUPEE,
        who,
        np.where(came_in, rupees, -rupees),
        age,
        np.minimum(seen, 30),
    )
    return f[n_week > 0].astype("float64")


def _positions(ids: pd.Index, wanted: pd.Series) -> np.ndarray:
    found = ids.get_indexer(wanted)
    if (found < 0).any():
        missing = wanted[found < 0].unique()[:3].tolist()
        raise ValueError(f"payments name accounts that are not in accounts: {missing}")
    return found


def _dwell(who: np.ndarray, age: np.ndarray, came_in: np.ndarray, n: int) -> np.ndarray:
    """Median minutes from each payment in to the account's next payment out."""
    moves = pd.DataFrame({"who": who, "age": age, "came_in": came_in})
    # Oldest first. At the same moment, money comes in before it goes out.
    moves = moves.sort_values(["who", "age", "came_in"], ascending=[True, False, False])
    next_out = moves["age"].mask(moves["came_in"]).groupby(moves["who"]).bfill()
    wait = (moves["age"] - next_out)[moves["came_in"]] * MINUTES_PER_DAY
    return wait.groupby(moves["who"]).median().reindex(range(n)).to_numpy()


def _longest_gap(who: np.ndarray, age: np.ndarray, start: np.ndarray) -> np.ndarray:
    """Longest quiet time, in days, from `start` days ago until the 7-day window begins."""
    everyone = np.arange(len(start))
    rows = (age >= 7) & (age < start[who])
    accounts = np.concatenate([everyone, who[rows], everyone])
    ages = np.concatenate([start, age[rows], np.full(len(start), 7.0)])
    order = np.lexsort([-ages, accounts])
    accounts, ages = accounts[order], ages[order]
    same = accounts[1:] == accounts[:-1]
    longest = np.zeros(len(start))
    np.maximum.at(longest, accounts[1:][same], (ages[:-1] - ages[1:])[same])
    return longest


def _balance_ratio(
    initial: np.ndarray, who: np.ndarray, change: np.ndarray, age: np.ndarray, span: np.ndarray
) -> np.ndarray:
    """Balance now over its average, by time, across the last `span` days."""
    n = len(initial)
    now = initial + np.bincount(who, weights=change, minlength=n)
    # A change made halfway through the span counts for half of the average.
    days = span[who]
    share = np.divide(np.minimum(age, days), days, out=np.ones(len(who)), where=days > 0)
    average = initial + np.bincount(who, weights=change * share, minlength=n)
    return now / np.maximum(average, 1)
