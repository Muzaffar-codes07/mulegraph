"""Per-account features and graph snapshots at a checkpoint (04 TRD).

Every function here first drops payments after the checkpoint, so nothing from the
future can reach a feature. tests/features/test_features.py guards this.

`account_features` needs only pandas, so the baselines can use it without PyTorch.
"""

from datetime import timedelta
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from mulegraph.io import FEATURE_COLUMNS

if TYPE_CHECKING:
    from torch_geometric.data import Data

__all__ = ["FEATURE_COLUMNS", "account_features", "snapshot"]

RUPEE = 100  # paise
ROUND = 1_000 * RUPEE
H24 = pd.Timedelta(hours=24)
D7 = pd.Timedelta(days=7)
D30 = pd.Timedelta(days=30)
D90 = pd.Timedelta(days=90)
DAY = pd.Timedelta(days=1)
MINUTE = pd.Timedelta(minutes=1)


def account_features(
    payments: pd.DataFrame, accounts: pd.DataFrame, checkpoint: pd.Timestamp
) -> pd.DataFrame:
    """The 18 features of every account active in the 7 days up to `checkpoint`.

    Returns one row per account, indexed by account_id in sorted order, with the columns of
    mulegraph.io.FEATURE_COLUMNS. dwell_median_min is empty when no money left the account
    after arriving.
    """
    c = pd.Timestamp(checkpoint)
    past = payments[payments["ts"] <= c]  # the only place payments are read
    legs = _legs(past)

    week = legs[legs["ts"] > c - D7]
    ids = pd.Index(np.sort(week["account"].unique()), name="account_id")
    out = pd.DataFrame(index=ids, columns=list(FEATURE_COLUMNS), dtype="float64")
    if ids.empty:
        return out

    day = week[week["ts"] > c - H24]
    acc = accounts.set_index("account_id").reindex(ids)

    for direction in ("in", "out"):
        d = day[day["dir"] == direction].groupby("account")["amount"]
        out[f"{direction}_count_24h"] = d.size()
        out[f"{direction}_amt_24h"] = np.log1p(d.sum() / RUPEE)
        w = week[week["dir"] == direction].groupby("account")["amount"].sum()
        out[f"{direction}_amt_7d"] = np.log1p(w / RUPEE)
    counts = ["in_count_24h", "out_count_24h", "in_amt_24h", "out_amt_24h"]
    out[counts + ["in_amt_7d", "out_amt_7d"]] = out[counts + ["in_amt_7d", "out_amt_7d"]].fillna(
        0.0
    )

    rupees_in = np.expm1(out["in_amt_24h"])
    rupees_out = np.expm1(out["out_amt_24h"])
    out["pass_through_24h"] = rupees_out / np.maximum(rupees_in, 1.0)

    out["dwell_median_min"] = _dwell_median_min(week)
    out["new_senders_24h"] = _new_senders(legs, day, c).reindex(ids, fill_value=0)

    by_account = week.groupby("account")
    out["uniq_cp_7d"] = by_account["cp"].nunique()
    out["fan_in_7d"] = week[week["dir"] == "in"].groupby("account")["cp"].nunique()
    out["fan_out_7d"] = week[week["dir"] == "out"].groupby("account")["cp"].nunique()
    out[["fan_in_7d", "fan_out_7d"]] = out[["fan_in_7d", "fan_out_7d"]].fillna(0.0)
    out["night_share_7d"] = (week["ts"].dt.hour < 5).groupby(week["account"]).mean()
    out["round_share_7d"] = (week["amount"] % ROUND == 0).groupby(week["account"]).mean()

    opened = acc["opened_at"]
    out["account_age_days"] = ((c - opened) / DAY).clip(lower=0)
    observed_from = past["ts"].min()
    out["dormant_days_before"] = _dormant_days(legs, opened, c - D7, observed_from)

    own_bank = week["account"].map(acc["bank_id"])
    cps = week.assign(other=week["cp_bank"] != own_bank).drop_duplicates(["account", "cp"])
    out["cross_bank_share_7d"] = cps.groupby("account")["other"].mean()

    out["balance_ratio"] = _balance_ratio(legs, acc, c)
    return out.astype("float64")


def snapshot(
    payments: pd.DataFrame,
    accounts: pd.DataFrame,
    checkpoint: pd.Timestamp,
    window: timedelta = timedelta(days=7),
) -> "Data":
    """The payment graph at `checkpoint`, built from payments with c - window < ts <= c.

    data.x holds account_features in data.account_ids order. Edges src -> dst carry
    (count, log of total rupees, hours since the first payment, hours since the last).
    A missing dwell time is filled with the window length, as money that never left.
    """
    import torch
    from torch_geometric.data import Data

    c = pd.Timestamp(checkpoint)
    window = pd.Timedelta(window)
    feats = account_features(payments, accounts, c)
    recent = payments[(payments["ts"] > c - window) & (payments["ts"] <= c)]

    endpoints = pd.Index(pd.unique(recent[["src_account", "dst_account"]].to_numpy().ravel()))
    nodes = feats.index.union(endpoints)
    x = feats.reindex(nodes)
    x["dwell_median_min"] = x["dwell_median_min"].fillna(window / MINUTE)
    x = x.fillna(0.0)

    # Group edges by node position, not by account ID text: much faster on 1M payments.
    edges = (
        pd.DataFrame(
            {
                "src": nodes.get_indexer(recent["src_account"]),
                "dst": nodes.get_indexer(recent["dst_account"]),
                "amount": recent["amount_paise"].to_numpy(),
                "ts": recent["ts"].to_numpy(),
            }
        )
        .groupby(["src", "dst"])
        .agg(
            count=("amount", "size"),
            total=("amount", "sum"),
            first=("ts", "min"),
            last=("ts", "max"),
        )
        .reset_index()
    )
    edge_index = edges[["src", "dst"]].to_numpy(dtype="int64").T
    hour = pd.Timedelta(hours=1)
    edge_attr = np.column_stack(
        [
            edges["count"].to_numpy(dtype="float64"),
            np.log1p(edges["total"].to_numpy(dtype="float64") / RUPEE),
            ((c - edges["first"]) / hour).to_numpy(dtype="float64"),
            ((c - edges["last"]) / hour).to_numpy(dtype="float64"),
        ]
    ).reshape(-1, 4)

    data = Data(
        x=torch.tensor(x.to_numpy(dtype="float32")).reshape(-1, len(FEATURE_COLUMNS)),
        edge_index=torch.tensor(edge_index).reshape(2, -1),
        edge_attr=torch.tensor(edge_attr, dtype=torch.float32),
    )
    data.account_ids = nodes.tolist()
    data.checkpoint = c
    return data


def _legs(p: pd.DataFrame) -> pd.DataFrame:
    """Each payment as two rows: the sender's 'out' leg and the receiver's 'in' leg."""
    common = {"ts": p["ts"].to_numpy(), "amount": p["amount_paise"].to_numpy()}
    out = pd.DataFrame(
        {
            "account": p["src_account"].to_numpy(),
            "cp": p["dst_account"].to_numpy(),
            "cp_bank": p["dst_bank"].to_numpy(),
            "dir": "out",
            **common,
        }
    )
    inn = pd.DataFrame(
        {
            "account": p["dst_account"].to_numpy(),
            "cp": p["src_account"].to_numpy(),
            "cp_bank": p["src_bank"].to_numpy(),
            "dir": "in",
            **common,
        }
    )
    return pd.concat([out, inn], ignore_index=True)


def _dwell_median_min(week: pd.DataFrame) -> pd.Series:
    """Median minutes from each payment in to the account's next payment out."""
    ins = week[week["dir"] == "in"][["account", "ts"]].sort_values("ts")
    outs = week[week["dir"] == "out"][["account", "ts"]].rename(columns={"ts": "out_ts"})
    if ins.empty or outs.empty:
        return pd.Series(dtype="float64")
    paired = pd.merge_asof(
        ins,
        outs.sort_values("out_ts"),
        left_on="ts",
        right_on="out_ts",
        by="account",
        direction="forward",
    ).dropna(subset=["out_ts"])
    return ((paired["out_ts"] - paired["ts"]) / MINUTE).groupby(paired["account"]).median()


def _new_senders(legs: pd.DataFrame, day: pd.DataFrame, c: pd.Timestamp) -> pd.Series:
    """Senders in the last 24 hours who had not paid the account in the 30 days before."""
    recent = day[day["dir"] == "in"][["account", "cp"]].drop_duplicates()
    before = legs[(legs["dir"] == "in") & (legs["ts"] > c - H24 - D30) & (legs["ts"] <= c - H24)][
        ["account", "cp"]
    ].drop_duplicates()
    seen = recent.merge(before, on=["account", "cp"], how="left", indicator=True)
    new = seen[seen["_merge"] == "left_only"]
    return new.groupby("account").size().astype("float64")


def _dormant_days(
    legs: pd.DataFrame, opened: pd.Series, window_start: pd.Timestamp, observed_from: pd.Timestamp
) -> pd.Series:
    """Longest gap with no activity in the 90 days before the window.

    The gap is counted from the latest of: 90 days before the window, the opening date, and the
    first payment in the data. Before the data starts, quiet is missing data, not dormancy.
    """
    ids = opened.index
    floor = max(window_start - D90, observed_from)
    start = opened.fillna(floor).clip(lower=floor, upper=window_start)
    recent = legs[(legs["ts"] > floor) & (legs["ts"] <= window_start)]
    activity = recent[recent["account"].isin(ids)][["account", "ts"]]
    bounds = pd.concat(
        [
            pd.DataFrame({"account": ids, "ts": start.to_numpy()}),
            activity,
            pd.DataFrame({"account": ids, "ts": window_start}),
        ],
        ignore_index=True,
    )
    bounds = bounds[bounds["ts"] >= bounds["account"].map(start)]
    bounds = bounds.sort_values(["account", "ts"])
    gaps = bounds.groupby("account")["ts"].diff() / DAY
    return gaps.groupby(bounds["account"]).max().reindex(ids).fillna(0.0)


def _balance_ratio(legs: pd.DataFrame, acc: pd.DataFrame, c: pd.Timestamp) -> pd.Series:
    """Balance now divided by the time-weighted average balance over the last 30 days.

    For an account opened within the 30 days, the average runs from its opening date.
    Assumes no account moves money before it opens.
    """
    ids = acc.index
    cut = c - D30
    signed = np.where(legs["dir"] == "in", legs["amount"], -legs["amount"])
    flows = pd.DataFrame({"account": legs["account"], "ts": legs["ts"], "delta": signed})
    initial = acc["initial_balance_paise"].fillna(0).astype("float64")

    older = flows[flows["ts"] <= cut]
    at_start = initial.add(older.groupby("account")["delta"].sum(), fill_value=0).reindex(ids)
    inside = flows[(flows["ts"] > cut) & flows["account"].isin(ids)].sort_values(["account", "ts"])
    now = at_start.add(inside.groupby("account")["delta"].sum(), fill_value=0)

    balance = inside["account"].map(at_start) + inside.groupby("account")["delta"].cumsum()
    following = inside.groupby("account")["ts"].shift(-1).fillna(c)
    held = (balance * ((following - inside["ts"]) / DAY)).groupby(inside["account"]).sum()

    start = acc["opened_at"].fillna(cut).clip(lower=cut, upper=c)
    first = inside.groupby("account")["ts"].min().reindex(ids).fillna(c)
    held = held.reindex(ids, fill_value=0.0) + at_start * ((first - start) / DAY)
    span = (c - start) / DAY
    average = (held / span.where(span > 0)).fillna(now)
    return now / np.maximum(average, RUPEE)
