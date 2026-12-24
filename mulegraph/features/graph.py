"""The payment graph at a checkpoint. It needs PyTorch, so mulegraph.features doesn't import it."""

import numpy as np
import pandas as pd
import torch
from torch_geometric.data import Data

from mulegraph.features.account import DAY, MINUTES_PER_DAY, RUPEE, account_features

WEEK = 7 * DAY


def snapshot(
    payments: pd.DataFrame,
    accounts: pd.DataFrame,
    checkpoint: pd.Timestamp,
    window: pd.Timedelta = WEEK,
) -> Data:
    """Who paid whom in the window up to the checkpoint.

    x           one row of account features per active account, in the order of account_ids
    edge_index  one edge from payer to receiver, however many payments they made
    edge_attr   number of payments, log1p of total rupees, days since the first, days since the last

    A network can't take empty values. An empty dwell time becomes 7 days, the longest wait
    the features can see.
    """
    if window > WEEK:
        raise ValueError(f"the features cover 7 days, so the window can't be {window}")
    in_window = (payments["ts"] > checkpoint - window) & (payments["ts"] <= checkpoint)
    recent = payments.loc[in_window, ["ts", "src_account", "dst_account", "amount_paise"]]
    features = account_features(payments, accounts, checkpoint)

    src = features.index.get_indexer(recent["src_account"])
    dst = features.index.get_indexer(recent["dst_account"])
    # Keep only the accounts with a payment in the window, and number them from 0.
    active, node = np.unique(np.concatenate([src, dst]), return_inverse=True)
    x = features.iloc[active].fillna({"dwell_median_min": 7 * MINUTES_PER_DAY})

    joined = pd.DataFrame(
        {
            "src": node[: len(recent)],
            "dst": node[len(recent) :],
            "rupees": recent["amount_paise"].to_numpy() / RUPEE,
            "age": ((checkpoint - recent["ts"]) / DAY).to_numpy(),
        }
    ).groupby(["src", "dst"], as_index=False)
    edges = joined.agg(
        count=("rupees", "size"), total=("rupees", "sum"), first=("age", "max"), last=("age", "min")
    )
    edges["total"] = np.log1p(edges["total"])

    return Data(
        x=torch.tensor(x.to_numpy(), dtype=torch.float32),
        edge_index=torch.tensor(edges[["src", "dst"]].to_numpy().T, dtype=torch.long),
        edge_attr=torch.tensor(
            edges[["count", "total", "first", "last"]].to_numpy(), dtype=torch.float32
        ),
        account_ids=x.index.tolist(),
    )
