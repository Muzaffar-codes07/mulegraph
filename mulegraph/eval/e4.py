"""E4: what is lost when each bank sees only its own customers? (#78)

The alerts are made in three ways, and compared on the test days of level 3:

central        one model that sees every payment, and one queue for all banks
central_split  the same scores, but each bank has its own queue
per_bank       each bank trains its own model on the payments it saw, and has its own queue

The step from the first to the second shows what splitting the queue costs, and the step to the
third what seeing less costs. The central scores are those of E1, from python -m mulegraph.score.
"""

from collections.abc import Sequence
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from mulegraph.eval.data import LabelledData
from mulegraph.eval.metrics import caught_within, delays, first_alerts
from mulegraph.eval.split import from_earlier_parts, new_mules, split_rings, times
from mulegraph.features import account_features
from mulegraph.features.graph import snapshot
from mulegraph.io import ACCOUNTS, FEATURE_COLUMNS, PAYMENTS, SCORES, Meta, read_table
from mulegraph.models.base import Checkpoint
from mulegraph.models.hybrid import MuleGraphScorer, _split
from mulegraph.models.per_account import PerAccountScorer
from mulegraph.truth import ACCOUNTS_TRUTH, PAYMENTS_TRUTH

LEVEL = 3
SEEDS = (42, 43, 44)
BUDGETS = (10, 20, 50)  # places in the alert queues each day, for all banks together
MAIN_BUDGET = 50
METHODS = {"mulegraph": MuleGraphScorer, "per_account": PerAccountScorer}
NUMBERS = ["caught_24h", "caught_end", "delay_median_h"]
# Only an account's own bank knows when it was opened and how much is in it.
UNKNOWN = ["account_age_days", "dormant_days_before", "balance_ratio"]


class OneBank(LabelledData):
    """The dataset as one bank sees it: every payment with one of its customers on either side.

    Only its own customers have features, labels and scores. Other accounts are in the graph,
    with what the bank can work out from the payments it saw.
    """

    def __init__(self, folder: Path, bank: str):
        super().__init__(folder)
        seen = (self.payments["src_bank"] == bank) | (self.payments["dst_bank"] == bank)
        self.payments = self.payments[seen].reset_index(drop=True)
        self._own = set(self.accounts.loc[self.accounts["bank_id"] == bank, "account_id"])
        self.n_customers = sum(not name.startswith("CASH_") for name in self._own)

    def checkpoint(self, ts: pd.Timestamp) -> Checkpoint:
        features = account_features(self.payments, self.accounts, ts)
        graph = snapshot(self.payments, self.accounts, ts)
        stranger = [i for i, name in enumerate(graph.account_ids) if name not in self._own]
        for name in UNKNOWN:
            graph.x[stranger, FEATURE_COLUMNS.index(name)] = 0
        return Checkpoint(ts, features[features.index.isin(self._own)], graph)


def run() -> dict:
    """The content of results/e4.json.

    rows: the average over the seeds for each way and method, at the main number of places.
    details: the same numbers for each seed and number of places.
    rings: see rings_seen().
    """
    found, rings, runs = [], [], []
    for seed in SEEDS:
        folder = Path(f"data/sim/level{LEVEL}_seed{seed}")
        meta = Meta.read(folder)
        if (meta.level, meta.seed) != (LEVEL, seed):
            raise ValueError(f"{folder} holds level {meta.level} seed {meta.seed}")
        found.append(measure(folder, BUDGETS).assign(seed=seed))
        rings.append({"seed": seed} | rings_seen(folder))
        runs.append(pq.read_schema(folder / SCORES.filename).metadata[b"run_id"].decode())
    numbers = [*NUMBERS, "banks_with_model"]
    details = pd.concat(found)[["seed", "budget", "view", "model", *numbers]]
    main = details[details["budget"] == MAIN_BUDGET].groupby(["view", "model"], sort=False)
    # Without skipping: a way that caught nobody with one seed has no average delay.
    average = main[numbers].mean(skipna=False).reset_index()
    return {
        "exp": "e4",
        "level": LEVEL,
        "run_id": ", ".join(runs),
        "budget": MAIN_BUDGET,
        "seeds": list(SEEDS),
        "rows": _records(average),
        "rings": rings,
        "details": _records(details),
    }


def measure(folder: Path, budgets: Sequence[int]) -> pd.DataFrame:
    """The numbers of E1 for each way, method and number of places, on the test days.

    banks_with_model: how many banks could train a model. The others raise no alerts, but their
    places don't go to anyone else.
    """
    meta = Meta.read(folder)
    n_days = (pd.Timestamp(meta.end_ts) - pd.Timestamp(meta.start_ts)).days
    accounts = read_table(folder, ACCOUNTS).set_index("account_id")
    bank_of = accounts.loc[~accounts.index.str.startswith("CASH_"), "bank_id"]
    sizes = bank_of.value_counts().sort_index()
    truth = read_table(folder, ACCOUNTS_TRUTH)
    dealt_with = from_earlier_parts(truth, "test", n_days)

    alerts: dict[tuple, list[pd.Series]] = {}
    learned = dict.fromkeys(METHODS, 0)

    def add(view: str, model: str, scores: pd.DataFrame, bank: str | None = None) -> None:
        queued = scores[~scores["account_id"].isin(dealt_with)]
        for budget in budgets:
            places = budget if bank is None else split_places(sizes, budget)[bank]
            found = alerts.setdefault((view, model, budget), [])
            if places:
                found.append(first_alerts(queued, places))

    central = read_table(folder, SCORES)
    for model in METHODS:
        scores = central[central["model"] == model]
        add("central", model, scores)
        for bank in sizes.index:
            add("central_split", model, scores[scores["account_id"].map(bank_of) == bank], bank)
    for bank in sizes.index:
        for model, scores in bank_scores(folder, bank).items():
            learned[model] += 1
            add("per_bank", model, scores, bank)
        print(f"{folder.name}: bank {bank} is done", flush=True)

    first_scam_in, end = new_mules(truth, "test", n_days), times("test", n_days)[-1]
    rows = []
    for view in ("central", "central_split", "per_bank"):
        for model in METHODS:
            for budget in budgets:
                found = alerts.get((view, model, budget), [])
                first = pd.concat(found) if found else pd.Series(dtype="datetime64[us]")
                delay = delays(first, first_scam_in, end)
                rows.append(
                    {
                        "view": view,
                        "model": model,
                        "budget": budget,
                        "caught_24h": caught_within(first, first_scam_in, end),
                        "caught_end": delay.notna().mean(),
                        "delay_median_h": delay.median() / pd.Timedelta(hours=1),
                        "banks_with_model": learned[model] if view == "per_bank" else None,
                    }
                )
    return pd.DataFrame(rows).astype({"banks_with_model": "float64"})


def bank_scores(folder: Path, bank: str, part: str = "test") -> dict[str, pd.DataFrame]:
    """Train each method on what one bank sees, and score its customers at every hour of a part.

    A method that can't learn there is left out.
    """
    data = OneBank(folder, bank)
    train, val = data.training("train"), data.training("validation")
    if not _mules(val):
        # Validation only decides when the network stops. Its own training data ends earlier.
        val = _split(train)[1]
    scorers = {}
    for model, method in METHODS.items():
        if can_learn(model, train) and _mules(val):
            scorers[model] = method()
            scorers[model].fit(train, val)
    found: dict[str, list[pd.DataFrame]] = {model: [] for model in scorers}
    for ts in times(part, data.n_days) if scorers else []:
        cp = data.checkpoint(ts)
        for model, scorer in scorers.items():
            score = scorer.score(cp).rename("score").rename_axis("account_id").reset_index()
            score = score[~score["account_id"].str.startswith("CASH_")]
            found[model].append(score.assign(checkpoint_ts=ts))
    return {model: pd.concat(tables, ignore_index=True) for model, tables in found.items()}


def can_learn(model: str, train: list[Checkpoint]) -> bool:
    """Whether there is a mule to learn from. MuleGraph needs one for each of its two steps."""
    parts = _split(train) if model == "mulegraph" else [train]
    return all(_mules(part) for part in parts)


def split_places(sizes: pd.Series, places: int) -> pd.Series:
    """Divide the places by size. Those left after rounding down go to the largest remainders."""
    exact = sizes * places / sizes.sum()
    whole = exact.astype("int64")
    rest = (exact - whole).round(9).sort_values(ascending=False, kind="stable")
    whole[rest.index[: places - whole.sum()]] += 1
    return whole


def rings_seen(folder: Path) -> dict[str, float]:
    """How much of each gang of the test days one bank can see.

    A bank sees a payment of stolen money if it is the payer's or the receiver's bank.

    not_fully_seen: the gangs with no bank that saw all of these payments.
    most_seen_share: the share of its payments that the bank with the best view saw, on average.
    """
    meta = Meta.read(folder)
    n_days = (pd.Timestamp(meta.end_ts) - pd.Timestamp(meta.start_ts)).days
    truth = read_table(folder, ACCOUNTS_TRUTH)
    ring_of = truth.set_index("account_id")["ring_id"]
    stolen = read_table(folder, PAYMENTS_TRUTH).dropna(subset="scam_case_id")
    payments = read_table(folder, PAYMENTS).merge(stolen, on="txn_id")
    ring = payments["src_account"].map(ring_of).fillna(payments["dst_account"].map(ring_of))
    payments = payments[ring.isin(split_rings(truth, n_days)["test"])]
    shares = pd.DataFrame(
        {
            bank: ((payments["src_bank"] == bank) | (payments["dst_bank"] == bank))
            .groupby(ring)
            .mean()
            for bank in sorted({*payments["src_bank"], *payments["dst_bank"]})
        }
    )
    best = shares.max(axis=1)
    return {
        "rings": len(best),
        "not_fully_seen": int((best < 1).sum()),
        "most_seen_share": round(float(best.mean()), 4),
    }


def _mules(checkpoints: list[Checkpoint]) -> int:
    return sum(int(cp.labels.sum()) for cp in checkpoints)


def _records(table: pd.DataFrame) -> list[dict]:
    """Rows for JSON, which has no NaN."""
    rows = table.round(4).astype(object)
    return rows.where(table.notna(), None).to_dict("records")
