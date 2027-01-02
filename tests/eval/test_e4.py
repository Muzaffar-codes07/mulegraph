"""E4 on a small made-up dataset with two banks, small enough to work out every number by hand."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from mulegraph import io
from mulegraph.days import DAY_1
from mulegraph.eval import e4
from mulegraph.eval.__main__ import main
from mulegraph.truth import ACCOUNTS_TRUTH, PAYMENTS_TRUTH

N_DAYS = 14  # training is days 1-7, validation 8-9 and the test 10-14
HOURS = pd.date_range(DAY_1 + pd.Timedelta(days=9), DAY_1 + pd.Timedelta(days=14), freq="h")[1:]
NUMBERS = ["caught_24h", "caught_end", "delay_median_h"]


def at(day: int, hour: int) -> pd.Timestamp:
    return DAY_1 + pd.Timedelta(days=day - 1, hours=hour)


# Bank A has twelve customers and bank B eight, so of five places A gets three and B two.
# The ordinary ones have lower IDs, so they go first at equal scores. There are enough of them to
# fill all places until the stolen money comes.
ORDINARY_A = [f"A{i:06d}" for i in range(1, 10)]
ORDINARY_B = [f"A{i:06d}" for i in range(11, 16)]
VICTIM, A_TRAIN, A_VAL, A_TEST, B_TRAIN, B_TEST = (f"A{i:06d}" for i in range(20, 26))
BANK = dict.fromkeys([*ORDINARY_A, A_TRAIN, A_VAL, A_TEST, "CASH_A"], "A")
BANK |= dict.fromkeys([*ORDINARY_B, VICTIM, B_TRAIN, B_TEST], "B")
RINGS = {A_TRAIN: "R000", B_TRAIN: "R000", A_VAL: "R001", A_TEST: "R002", B_TEST: "R002"}

# when, from, to, rupees, scam case
SCAMS = [
    (at(2, 5), VICTIM, A_TRAIN, 50_000, "S0001"),
    (at(2, 6), A_TRAIN, B_TRAIN, 50_000, "S0001"),
    (at(6, 5), VICTIM, A_TRAIN, 50_000, "S0002"),
    (at(8, 5), VICTIM, A_VAL, 50_000, "S0003"),
    (at(11, 5), VICTIM, A_TEST, 50_000, "S0004"),
    (at(11, 7), A_TEST, B_TEST, 40_000, "S0004"),
    (at(11, 9), B_TEST, "CASH_A", 40_000, "S0004"),
]
# The ordinary customers get a bit every day from the next one at their bank, and the gangs and the
# victim pay a bit, so everyone has features at every hour.
DAILY = [
    (at(day, 1), payer, receiver, 10, None)
    for day in range(1, 15)
    for bank in (ORDINARY_A, ORDINARY_B)
    for payer, receiver in zip(bank, [*bank[1:], bank[0]], strict=True)
]
DAILY += [
    (at(day, 2), name, ORDINARY_A[0], 10, None) for day in range(1, 15) for name in [*RINGS, VICTIM]
]


def make(folder: Path, payments=(*DAILY, *SCAMS), rings=RINGS, seed: int = 42) -> Path:
    """A dataset folder with the files that E4 reads. The central scores are all equal."""
    table = pd.DataFrame(payments, columns=["ts", "src_account", "dst_account", "rupees", "case"])
    table = table.sort_values("ts", ignore_index=True)
    table = table.assign(
        txn_id=range(1, len(table) + 1),
        ts=table["ts"].astype("datetime64[us]"),
        amount_paise=table["rupees"] * 100,
        channel=["ATM_CASHOUT" if dst == "CASH_A" else "P2P" for dst in table["dst_account"]],
        src_bank=table["src_account"].map(BANK),
        dst_bank=table["dst_account"].map(BANK),
    )
    io.write_table(table[io.PAYMENTS.schema.names], folder, io.PAYMENTS)
    cases = table[["txn_id", "case"]].rename(columns={"case": "scam_case_id"})
    io.write_table(cases, folder, PAYMENTS_TRUTH)
    accounts = pd.DataFrame(
        {
            "account_id": list(BANK),
            "bank_id": list(BANK.values()),
            "persona": ["cash_sink" if name == "CASH_A" else "salaried" for name in BANK],
            "opened_at": pd.Series([at(-99, 0)] * len(BANK), dtype="datetime64[us]"),
            "initial_balance_paise": 100_000_000,
        }
    )
    io.write_table(accounts, folder, io.ACCOUNTS)
    first = table[table["case"].notna()].groupby("dst_account")["ts"].min()
    since = pd.Series([first.get(n) if n in rings else None for n in BANK], dtype="datetime64[us]")
    truth = pd.DataFrame(
        {
            "account_id": list(BANK),
            "role": ["mule_l1" if name in rings else "normal" for name in BANK],
            "ring_id": [rings.get(name) for name in BANK],
            "recruited_at": since,
            "first_scam_in_at": since,
        }
    )
    io.write_table(truth, folder, ACCOUNTS_TRUTH)
    nothing = pd.DataFrame(columns=io.COMPLAINTS.schema.names)
    nothing = nothing.astype({"txn_id": "int64", "amount_paise": "int64"})
    io.write_table(nothing, folder, io.COMPLAINTS)
    end = DAY_1 + pd.Timedelta(days=N_DAYS)
    io.Meta(3, seed, str(DAY_1), str(end), len(BANK), len(table), 3, "abc").write(folder)
    write_scores(folder, {}, run_id=f"run{seed}")
    return folder


def write_scores(folder: Path, high: dict[str, tuple], run_id: str = "run42") -> None:
    """Central scores: what is given, from the given time on. Everyone else gets 0.1."""
    never = (HOURS[-1] + pd.Timedelta(hours=1), 0.1)
    rows = [
        (model, ts, name, high[name][1] if ts >= high.get(name, never)[0] else 0.1)
        for model in io.MODELS
        for ts in HOURS
        for name in BANK
        if name != "CASH_A"
    ]
    table = pd.DataFrame(rows, columns=io.SCORES.schema.names)
    schema = io.SCORES.schema.with_metadata({"run_id": run_id})
    table = pa.Table.from_pandas(table, schema=schema, preserve_index=False)
    pq.write_table(table, folder / io.SCORES.filename)


class MoneyIn:
    """Stands in for a model: the more money came in today, the higher the score."""

    fitted: list[tuple] = []

    def fit(self, train, val) -> None:
        self.fitted.append((train, val))

    def score(self, cp) -> pd.Series:
        return (cp.features["in_amt_24h"] / 20).rename("score")


@pytest.fixture(autouse=True)
def stand_ins(monkeypatch):
    monkeypatch.setattr(MoneyIn, "fitted", [])
    monkeypatch.setattr(e4, "METHODS", {"mulegraph": MoneyIn, "per_account": MoneyIn})


def numbers(table: pd.DataFrame, view: str, budget: int, model: str = "mulegraph") -> dict:
    chosen = (table["view"] == view) & (table["model"] == model) & (table["budget"] == budget)
    [row] = table[chosen].to_dict("records")
    return row


@pytest.mark.parametrize(
    ("sizes", "places", "expected"),
    [
        ({"A": 60, "B": 40}, 10, {"A": 6, "B": 4}),
        ({"A": 50, "B": 30, "C": 20}, 4, {"A": 2, "B": 1, "C": 1}),  # exactly 2, 1.2 and 0.8
        ({"A": 10, "B": 10, "C": 10}, 2, {"A": 1, "B": 1, "C": 0}),
        ({"A": 99, "B": 1}, 3, {"A": 3, "B": 0}),
    ],
)
def test_places_are_split_by_size_and_none_is_lost(sizes, places, expected):
    assert e4.split_places(pd.Series(sizes), places).to_dict() == expected


def test_a_bank_has_features_and_labels_only_for_its_own_customers(tmp_path):
    bank = e4.OneBank(make(tmp_path), "B")
    cp = bank.training("train")[-1]
    assert set(cp.features.index) == {*ORDINARY_B, VICTIM, B_TRAIN, B_TEST}
    # B_TEST has no label, because its gang starts later.
    assert cp.labels.to_dict() == dict.fromkeys([*ORDINARY_B, VICTIM], 0) | {B_TRAIN: 1}


def test_a_bank_knows_its_own_customers_as_well_as_the_central_view_does(tmp_path):
    folder = make(tmp_path)
    everything = e4.LabelledData(folder).checkpoint(at(11, 12))
    for bank in "AB":
        own = e4.OneBank(folder, bank).checkpoint(at(11, 12)).features
        pd.testing.assert_frame_equal(own, everything.features.loc[own.index])


def test_other_banks_customers_are_known_only_from_the_payments_the_bank_saw(tmp_path):
    cp = e4.OneBank(make(tmp_path), "B").checkpoint(at(11, 12))
    nodes = pd.DataFrame(cp.graph.x.numpy(), cp.graph.account_ids, list(io.FEATURE_COLUMNS))
    assert ORDINARY_A[1] not in nodes.index  # it only has payments inside bank A
    # It got 50,000 from VICTIM and sent 40,000 to B_TEST. Its 10 rupees inside bank A stay hidden.
    assert np.expm1(nodes.loc[A_TEST, "in_amt_24h"]) == pytest.approx(50_000, rel=1e-5)
    assert np.expm1(nodes.loc[A_TEST, "out_amt_24h"]) == pytest.approx(40_000, rel=1e-5)
    only_its_bank_knows = ["account_age_days", "dormant_days_before", "balance_ratio"]
    strangers = [A_TEST, ORDINARY_A[0], "CASH_A"]
    assert (nodes.loc[strangers, only_its_bank_knows] == 0).all(axis=None)
    assert (nodes.loc[[VICTIM, B_TEST], ["account_age_days", "balance_ratio"]] > 0).all(axis=None)


def test_no_payment_between_two_strangers_is_in_a_banks_graph(tmp_path):
    graph = e4.OneBank(make(tmp_path), "B").checkpoint(at(11, 12)).graph
    pairs = {tuple(graph.account_ids[i] for i in pair) for pair in graph.edge_index.T.tolist()}
    assert (VICTIM, A_TEST) in pairs
    assert all("B" in (BANK[payer], BANK[receiver]) for payer, receiver in pairs)


def test_all_three_ways(tmp_path):
    folder = make(tmp_path)
    # Central scores find both mules at once. B_TEST looks worst of all.
    write_scores(folder, {A_TEST: (at(11, 5), 0.8), B_TEST: (at(11, 7), 0.9)})
    found = e4.measure(folder, [1, 5])
    for view in ("central", "central_split", "per_bank"):
        row = numbers(found, view, 5)
        assert (row["caught_24h"], row["caught_end"], row["delay_median_h"]) == (1, 1, 0)
    # The only place is for bank A, the larger one. Only the single queue can give it to B_TEST.
    assert numbers(found, "central", 1)["caught_end"] == 1
    assert numbers(found, "central_split", 1)["caught_end"] == 0.5
    assert numbers(found, "per_bank", 1)["caught_end"] == 0.5
    assert numbers(found, "per_bank", 1)["banks_with_model"] == 2
    assert pd.isna(numbers(found, "central", 1)["banks_with_model"])


def test_gangs_from_before_the_measured_days_take_no_place(tmp_path):
    again = (at(11, 5), VICTIM, A_TRAIN, 90_000, "S0005")
    folder = make(tmp_path, payments=[*DAILY, *SCAMS, again])
    write_scores(folder, {A_TRAIN: (at(11, 5), 0.9), A_TEST: (at(11, 5), 0.8)})
    found = e4.measure(folder, [1])
    for view in ("central", "central_split", "per_bank"):
        # A_TRAIN looks worse than A_TEST, which would have to wait a day for the only place.
        assert numbers(found, view, 1)["delay_median_h"] == 0


def test_a_bank_that_never_saw_a_mule_has_no_alerts_but_keeps_its_places(tmp_path):
    rings = {name: ring for name, ring in RINGS.items() if name != B_TRAIN}
    row = numbers(e4.measure(make(tmp_path, rings=rings), [5]), "per_bank", 5)
    assert row["caught_end"] == 0.5  # A_TEST, but not B_TEST
    assert row["banks_with_model"] == 1


def test_mulegraph_needs_a_mule_early_and_late_in_the_training_days(tmp_path):
    """The early days train its network, and the late ones its XGBoost."""
    later = [(at(6, 6), *row[1:]) if row[2] == B_TRAIN else row for row in SCAMS]
    train = e4.OneBank(make(tmp_path, payments=[*DAILY, *later]), "B").training("train")
    assert e4.can_learn("per_account", train)
    assert not e4.can_learn("mulegraph", train)
    train = e4.OneBank(tmp_path, "A").training("train")
    assert e4.can_learn("mulegraph", train)


def test_without_a_mule_on_the_validation_days_the_late_training_days_are_used(tmp_path):
    folder = make(tmp_path)
    for bank in "AB":
        e4.bank_scores(folder, bank)
    of_a, _, of_b, _ = ([cp.ts for cp in val] for _, val in MoneyIn.fitted)
    assert (min(of_a), max(of_a)) == (at(8, 6), at(10, 0))  # A_VAL is its customer
    assert (min(of_b), max(of_b)) == (at(5, 12), at(8, 0))
    assert all(max(cp.ts for cp in train) == at(8, 0) for train, _ in MoneyIn.fitted)


def test_rings_no_single_bank_fully_sees(tmp_path):
    # Bank A misses nothing of R002: each of its payments has one side there.
    found = e4.rings_seen(make(tmp_path / "one"))
    assert found == {"rings": 1, "not_fully_seen": 0, "most_seen_share": 1.0}

    # Now each bank also has a payment between two of its own customers.
    hidden = [
        (at(11, 8), B_TEST, ORDINARY_B[0], 5_000, "S0004"),
        (at(11, 8), A_TEST, ORDINARY_A[0], 5_000, "S0004"),
    ]
    found = e4.rings_seen(make(tmp_path / "two", payments=[*DAILY, *SCAMS, *hidden]))
    assert found == {"rings": 1, "not_fully_seen": 1, "most_seen_share": 0.8}


def test_the_results_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(e4, "BUDGETS", (2, 3))
    monkeypatch.setattr(e4, "MAIN_BUDGET", 3)
    for seed in e4.SEEDS:
        folder = make(tmp_path / f"data/sim/level3_seed{seed}", seed=seed)
    # The payments are the same for every seed, so the banks' scores need to be made only once.
    of_bank = {bank: e4.bank_scores(folder, bank) for bank in "AB"}
    monkeypatch.setattr(e4, "bank_scores", lambda _, bank: of_bank[bank])
    main(["E4"])
    body = json.loads((tmp_path / "results/e4.json").read_text(encoding="utf-8"))
    assert {name: body[name] for name in ("exp", "level", "run_id", "budget", "seeds")} == {
        "exp": "e4",
        "level": 3,
        "run_id": "run42, run43, run44",
        "budget": 3,
        "seeds": [42, 43, 44],
    }
    assert [(row["view"], row["model"]) for row in body["rows"]] == [
        (view, model)
        for view in ("central", "central_split", "per_bank")
        for model in ("mulegraph", "per_account")
    ]
    assert all(set(NUMBERS) < set(row) for row in body["rows"])
    assert len(body["details"]) == 3 * 2 * 3 * 2
    assert [row["seed"] for row in body["rings"]] == [42, 43, 44]
    assert body["rings"][0]["rings"] == 1


def test_the_wrong_dataset_is_refused(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    make(tmp_path / "data/sim/level3_seed42", seed=7)
    with pytest.raises(ValueError, match="seed 7"):
        e4.run()
