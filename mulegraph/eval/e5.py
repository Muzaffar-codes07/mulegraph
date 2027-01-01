"""E5: do the methods also work on data we didn't make? (#79)

The data is AMLworld HI-Small: ten days of made-up payments between bank accounts all over the
world. Get it first, with python scripts/get_amlworld.py.

AMLworld labels payments, not accounts. An account is positive from its first laundering payment
on, whether it sent or received it. Like a mule in our data, it has no label before that.

There is no alert queue here, only PR-AUC.
"""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.csv as csv
from sklearn.metrics import average_precision_score

from mulegraph.days import DAY_1
from mulegraph.eval.tune_baselines import xgboost_defaults, xgboost_settings
from mulegraph.features import account_features
from mulegraph.features.graph import snapshot
from mulegraph.io import FEATURE_COLUMNS
from mulegraph.models.base import BaseScorer, Checkpoint
from mulegraph.models.graphsage import load_settings
from mulegraph.models.hybrid import MuleGraphScorer, _split
from mulegraph.models.per_account import PerAccountScorer
from mulegraph.models.rules import RulesScorer

FILE = Path("data/amlworld/HI-Small_Trans.csv")
COLUMNS = (
    "ts from_bank from_number to_bank to_number received received_in paid paid_in format laundering"
).split()
FIRST_DAY = pd.Timestamp("2022-09-01")
DAY = pd.Timedelta(days=1)
# About 60%, 20% and 20% of the payments, as the publisher advises.
PARTS = {"train": (1, 6), "validation": (7, 8), "test": (9, 10)}
# After day 10 there are only 1,108 payments, and 59% of them are laundering. The date alone
# would give the answer away.
N_DAYS = 10
# The data has no opening dates and no balances.
UNKNOWN = ["account_age_days", "balance_ratio"]
SEEDS = (42, 43, 44)  # of the training. There is only one dataset.


class Amlworld:
    """The payments in the form that the features and the graph expect, kept in memory.

    They can't go through mulegraph.io, which only accepts our own banks and account IDs.
    Accounts are numbers here, because half a million IDs as text take too much memory.
    """

    def __init__(self, path: Path = FILE):
        table = _read(path)
        # The rates are the same on every day, so taking them from all days gives nothing away.
        rupees = table["paid"] * table["paid_in"].map(_rupees_per_unit(table))
        # An account number can exist at more than one bank.
        src = table["from_bank"] + "_" + table["from_number"]
        dst = table["to_bank"] + "_" + table["to_number"]
        keep = (table["ts"] < FIRST_DAY + N_DAYS * DAY) & (src != dst)
        table, src, dst = table[keep], src[keep], dst[keep]

        names = np.unique(np.concatenate([src.unique(), dst.unique()]).astype(object))
        ids = pd.Index(names)
        self.accounts = pd.DataFrame(
            {
                "account_id": np.arange(len(names)),
                "bank_id": [name.split("_")[0] for name in names],
                "opened_at": DAY_1 - 365 * DAY,  # unknown, see UNKNOWN
                "initial_balance_paise": 0,
            }
        )
        self.payments = pd.DataFrame(
            {
                "ts": table["ts"] - FIRST_DAY + DAY_1,
                "src_account": ids.get_indexer(src),
                "dst_account": ids.get_indexer(dst),
                "amount_paise": (rupees[keep] * 100).round().clip(lower=1).astype("int64"),
            }
        )
        bad = self.payments[table["laundering"] == 1]
        both = pd.concat([bad.set_index("src_account")["ts"], bad.set_index("dst_account")["ts"]])
        self._first_laundering = both.groupby(level=0).min().reindex(range(len(names)))

    def checkpoints(self, part: str) -> list[Checkpoint]:
        """One every 6 hours, with labels."""
        first, last = PARTS[part]
        start, end = DAY_1 + (first - 1) * DAY, DAY_1 + last * DAY
        return [self._checkpoint(ts, start) for ts in pd.date_range(start, end, freq="6h")[1:]]

    def _checkpoint(self, ts: pd.Timestamp, start: pd.Timestamp) -> Checkpoint:
        # 32 bits are enough for the models, and halve the memory.
        features = account_features(self.payments, self.accounts, ts).astype("float32")
        graph = snapshot(self.payments, self.accounts, ts)
        features[UNKNOWN] = 0
        graph.x[:, [FEATURE_COLUMNS.index(name) for name in UNKNOWN]] = 0

        since = self._first_laundering.loc[features.index]
        # Those that first launder in another part have no label, so no account is positive in two.
        positive = (since > start) & (since <= ts)
        labels = positive[positive | since.isna()].astype("int64").rename("label")
        return Checkpoint(ts, features, graph, labels)


def run(part: str = "test") -> dict:
    """The content of results/e5.json. Try things out on "validation", never on the test days.

    per_account_same_days is the per-account baseline trained only on the later checkpoints,
    the ones MuleGraph's XGBoost learns from. Early features are poor here, because they look
    back over 7 days that the data doesn't have yet. Without this row, a lead of MuleGraph could
    come from skipping those days instead of from the graph.
    """
    data = Amlworld()
    train, val = data.checkpoints("train"), data.checkpoints("validation")
    measured = val if part == "validation" else data.checkpoints(part)
    _, late = _split(train)

    found = []
    for seed in SEEDS:
        methods = [
            (MuleGraphScorer(replace(load_settings(), seed=seed)), "mulegraph", train),
            (PerAccountScorer(), "per_account", train),
            (PerAccountScorer(), "per_account_same_days", late),
            (RulesScorer(), "rules", train),
        ]
        with xgboost_settings(xgboost_defaults() | {"random_state": seed}):
            for scorer, name, learns_from in methods:
                scorer.fit(learns_from, val)
                found.append({"seed": seed, "model": name, "pr_auc": _pr_auc(scorer, measured)})
                print(found[-1], flush=True)
    average = pd.DataFrame(found).groupby("model")["pr_auc"].mean().round(4)
    return {
        "exp": "e5",
        "data": "AMLworld HI-Small",
        "part": part,
        "mule_share": round(float(pd.concat([cp.labels for cp in measured]).mean()), 4),
        "seeds": list(SEEDS),
        "rows": average.reset_index().to_dict("records"),
        "details": [row | {"pr_auc": round(row["pr_auc"], 4)} for row in found],
    }


def _read(path: Path) -> pd.DataFrame:
    numbers = {"received": "double", "paid": "double", "laundering": "int8"}
    table = csv.read_csv(
        path,
        read_options=csv.ReadOptions(column_names=COLUMNS, skip_rows=1),
        # Bank numbers start with zeros, so they must stay text.
        convert_options=csv.ConvertOptions(
            column_types={name: numbers.get(name, "string") for name in COLUMNS}
        ),
    ).to_pandas()
    table["ts"] = pd.to_datetime(table["ts"], format="%Y/%m/%d %H:%M")
    return table.sort_values("ts", kind="stable", ignore_index=True)


def _rupees_per_unit(table: pd.DataFrame) -> pd.Series:
    """What one unit of each currency is worth, from the payments that change currency."""
    dollar = "US Dollar"
    to_dollar = table[(table["received_in"] == dollar) & (table["paid_in"] != dollar)]
    from_dollar = table[(table["paid_in"] == dollar) & (table["received_in"] != dollar)]
    # Amounts are rounded to cents, so a tiny payment says little about the rate.
    to_dollar = to_dollar[to_dollar["paid"] > 1]
    from_dollar = from_dollar[from_dollar["received"] > 0.001]
    dollars = (to_dollar["received"] / to_dollar["paid"]).groupby(to_dollar["paid_in"]).median()
    other = (from_dollar["paid"] / from_dollar["received"]).groupby(from_dollar["received_in"])
    dollars = dollars.combine_first(other.median())
    dollars[dollar] = 1.0
    missing = sorted({*table["paid_in"], "Rupee"} - set(dollars.index))
    if missing:
        raise ValueError(f"no payment gives the rate of {', '.join(missing)}")
    return dollars / dollars["Rupee"]


def _pr_auc(scorer: BaseScorer, checkpoints: list[Checkpoint]) -> float:
    scores = [scorer.score(cp).loc[cp.labels.index] for cp in checkpoints]
    labels = pd.concat([cp.labels for cp in checkpoints])
    return float(average_precision_score(labels, pd.concat(scores)))
