"""E3 and E3b on a small made-up dataset, with every number worked out by hand, in rupees."""

import json
from pathlib import Path

import pandas as pd
import pytest

from mulegraph import io
from mulegraph.days import DAY_1
from mulegraph.eval import e3, e3b
from mulegraph.eval.__main__ import main
from mulegraph.truth import PAYMENTS_TRUTH, TAINT_LEDGER

N_DAYS = 14  # training is days 1-7, validation 8-9 and the test 10-14
VICTIM, MULE, NEXT, OTHER = (f"A{i:06d}" for i in range(4))
START = {VICTIM: 900_000, MULE: 1_000, NEXT: 0, OTHER: 0, "CASH_A": 0}


def at(day: int, time: str) -> pd.Timestamp:
    return DAY_1 + pd.Timedelta(days=day - 1) + pd.Timedelta(f"{time}:00")


# when, from, to, rupees, scam case
CASE = [
    (at(12, "10:00"), VICTIM, MULE, 50_000, "S0001"),
    (at(12, "10:20"), MULE, NEXT, 30_000, "S0001"),
    (at(12, "10:40"), NEXT, "CASH_A", 10_000, "S0001"),
]
# So at 13:00 the mule still has 20,000 of the stolen money, the next account has 20,000, and
# 10,000 is gone. But fifo takes the mule's own 1,000 first. It finds 21,000, 20,000 and 9,000.
REPORTS = [(1, at(12, "13:00"))]  # number of the payment, and when it was reported


def make(folder: Path, payments=CASE, reports=REPORTS, level: int = 3, seed: int = 42) -> Path:
    """A dataset folder with the files that E3 reads."""
    table = pd.DataFrame(payments, columns=["ts", "src_account", "dst_account", "rupees", "case"])
    table = table.assign(
        txn_id=range(1, len(table) + 1),
        ts=table["ts"].astype("datetime64[us]"),
        amount_paise=table["rupees"] * 100,
        channel=["ATM_CASHOUT" if dst == "CASH_A" else "P2P" for dst in table["dst_account"]],
        src_bank="A",
        dst_bank="A",
    )
    io.write_table(table[io.PAYMENTS.schema.names], folder, io.PAYMENTS)
    accounts = pd.DataFrame(
        {
            "account_id": list(START),
            "bank_id": "A",
            "persona": ["cash_sink" if name == "CASH_A" else "salaried" for name in START],
            "opened_at": pd.Series([DAY_1] * len(START), dtype="datetime64[us]"),
            "initial_balance_paise": [rupees * 100 for rupees in START.values()],
        }
    )
    io.write_table(accounts, folder, io.ACCOUNTS)
    reported = table.set_index("txn_id").loc[[txn for txn, _ in reports]]
    complaints = pd.DataFrame(
        {
            "complaint_id": [f"C{i:04d}" for i in range(1, len(reports) + 1)],
            "victim_account": VICTIM,
            "txn_id": [txn for txn, _ in reports],
            "amount_paise": reported["amount_paise"].to_numpy(),
            "reported_at": pd.Series([ts for _, ts in reports], dtype="datetime64[us]"),
        }
    )
    io.write_table(complaints, folder, io.COMPLAINTS)
    cases = table[["txn_id", "case"]].rename(columns={"case": "scam_case_id"})
    io.write_table(cases, folder, PAYMENTS_TRUTH)
    io.write_table(ledger(table), folder, TAINT_LEDGER)
    end = DAY_1 + pd.Timedelta(days=N_DAYS)
    io.Meta(
        level, seed, DAY_1.isoformat(), end.isoformat(), len(accounts), len(table), 1, "abc"
    ).write(folder)
    return folder


def ledger(payments: pd.DataFrame) -> pd.DataFrame:
    """Like the simulator's: a row for who sent the money, and one for who got it."""
    held, rows = {}, []
    for p in payments[payments["case"].notna()].itertuples():
        sides = [] if p.src_account == VICTIM else [(p.src_account, 0, p.amount_paise)]
        sides += [] if p.dst_account == "CASH_A" else [(p.dst_account, p.amount_paise, 0)]
        for account, money_in, money_out in sides:
            key = (p.case, account)
            held[key] = held.get(key, 0) + money_in - money_out
            rows.append((p.case, account, p.txn_id, p.ts, money_in, money_out, held[key]))
    return pd.DataFrame(rows, columns=TAINT_LEDGER.schema.names)


def measure(folder: Path) -> pd.DataFrame:
    return e3.measure(folder).set_index("rule")


def test_both_rules_on_a_case_worked_out_by_hand(tmp_path):
    found = measure(make(tmp_path))
    assert found.index.tolist() == ["fifo", "proportional"]
    assert found["complaints"].tolist() == [1, 1]
    assert found["stolen_paise"].tolist() == [5_000_000, 5_000_000]

    fifo = found.loc["fifo"]
    assert fifo["accuracy"] == pytest.approx(49 / 50)  # 20,000 + 20,000 + 9,000
    assert fifo["recoverable_paise"] == 4_100_000
    assert fifo["recoverable_right"] == pytest.approx(40 / 41)

    # 50 in 51 of the mule's rupees are stolen, so it sends 29,411.76 of them and keeps 20,588.24.
    # A third of what the next account got is then withdrawn: 9,803.92. It keeps 19,607.84.
    proportional = found.loc["proportional"]
    assert proportional["accuracy"] == pytest.approx((2_000_000 + 1_960_784 + 980_392) / 5_000_000)
    assert proportional["recoverable_paise"] == 2_058_824 + 1_960_784
    assert proportional["recoverable_right"] == pytest.approx(3_960_784 / 4_019_608)


def test_money_followed_to_the_wrong_account_does_not_count(tmp_path):
    """The mule forwards stolen money first, then pays someone else from its own 1,000."""
    payments = [
        (at(12, "10:00"), VICTIM, MULE, 4_000, "S0001"),
        (at(12, "10:10"), MULE, NEXT, 1_000, "S0001"),
        (at(12, "10:20"), MULE, OTHER, 1_000, None),
    ]
    fifo = measure(make(tmp_path, payments)).loc["fifo"]
    # Fifo finds 3,000 with the mule, which is right, and 1,000 with the wrong account.
    assert fifo["accuracy"] == pytest.approx(3 / 4)
    assert fifo["recoverable_paise"] == 400_000
    assert fifo["recoverable_right"] == pytest.approx(3 / 4)


def test_what_happens_after_the_report_does_not_count(tmp_path):
    """At 10:30 the next account still has all of its 30,000."""
    fifo = measure(make(tmp_path, reports=[(1, at(12, "10:30"))])).loc["fifo"]
    assert fifo["accuracy"] == pytest.approx(49 / 50)  # 20,000 + 29,000
    assert fifo["recoverable_paise"] == 5_000_000


def test_only_complaints_of_the_test_days(tmp_path):
    payments = [
        (at(8, "10:00"), VICTIM, OTHER, 100, "S0001"),
        (at(9, "10:00"), VICTIM, OTHER, 200, "S0002"),
        (at(14, "10:00"), VICTIM, OTHER, 400, "S0003"),
        (at(14, "11:00"), VICTIM, OTHER, 800, "S0004"),
    ]
    reports = [
        (1, at(9, "23:00")),  # in the validation days
        (2, at(10, "00:00")),  # the first moment of the test, though the payment was before it
        (3, at(14, "20:00")),
        (4, at(15, "00:00")),  # after the last payment, so we can't know where the money was
    ]
    found = measure(make(tmp_path, payments, reports))
    assert found["complaints"].tolist() == [2, 2]
    assert found["stolen_paise"].tolist() == [60_000, 60_000]


def test_accuracy_is_a_share_of_the_money_not_of_the_complaints(tmp_path):
    payments = [*CASE, (at(13, "10:00"), VICTIM, OTHER, 50_000, "S0002")]
    found = measure(make(tmp_path, payments, [*REPORTS, (4, at(13, "12:00"))]))
    assert found.loc["fifo", "accuracy"] == pytest.approx((49_000 + 50_000) / 100_000)

    payments[-1] = (at(13, "10:00"), VICTIM, OTHER, 450_000, "S0002")
    found = measure(make(tmp_path, payments, [*REPORTS, (4, at(13, "12:00"))]))
    assert found.loc["fifo", "accuracy"] == pytest.approx((49_000 + 450_000) / 500_000)


def test_cases_with_one_payment_also_get_their_own_number(tmp_path):
    """The answers are per case, so two payments in one case can't be told apart there."""
    payments = [
        *CASE,
        (at(13, "10:00"), VICTIM, OTHER, 10_000, "S0002"),
        (at(13, "11:00"), VICTIM, OTHER, 10_000, "S0002"),
    ]
    found = measure(make(tmp_path, payments, [*REPORTS, (4, at(13, "12:00"))]))
    assert found.loc["fifo", "accuracy"] == pytest.approx((49_000 + 10_000) / 60_000)
    assert found.loc["fifo", "accuracy_one_payment"] == pytest.approx(49 / 50)

    found = measure(make(tmp_path, payments, [(4, at(13, "12:00"))]))
    assert found["accuracy_one_payment"].isna().all()


def test_no_complaints_in_the_test_days_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="no complaints in the test days"):
        e3.measure(make(tmp_path, reports=[(1, at(15, "00:00"))]))


def test_the_result_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(e3, "SEEDS", (42, 43))
    make(tmp_path / "data/sim/level3_seed42", seed=42)
    make(tmp_path / "data/sim/level3_seed43", reports=[(1, at(12, "10:10"))], seed=43)
    main(["E3"])

    body = json.loads((tmp_path / "results/e3.json").read_text(encoding="utf-8"))
    assert (body["exp"], body["level"], body["seeds"]) == ("e3", 3, [42, 43])
    assert [(d["seed"], d["rule"]) for d in body["details"]] == [
        (42, "fifo"),
        (42, "proportional"),
        (43, "fifo"),
        (43, "proportional"),
    ]
    fifo = body["rows"][0]
    assert fifo["rule"] == "fifo"
    assert fifo["accuracy"] == pytest.approx((0.98 + 1) / 2)  # with seed 43 nothing had moved yet
    assert fifo["recoverable_paise"] == (4_100_000 + 5_000_000) / 2
    times = [d["ms_max"] for d in body["details"] if d["rule"] == "fifo"]
    assert fifo["ms_max"] == max(times) > 0


def test_a_folder_with_another_dataset_is_an_error(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    make(tmp_path / "data/sim/level3_seed42", level=2)
    with pytest.raises(ValueError, match="holds level 2 seed 42"):
        e3.run()


# E3b: nobody here has money of their own, so both rules find exactly the stolen money.
LEAKING = [
    (at(10, "10:00"), VICTIM, OTHER, 50_000, "S0001"),
    (at(10, "10:30"), OTHER, NEXT, 30_000, "S0001"),
    (at(10, "14:00"), NEXT, "CASH_A", 10_000, "S0001"),  # after 4 hours
    (at(11, "09:00"), OTHER, "CASH_A", 15_000, "S0001"),  # after 23 hours
    (at(12, "10:00"), NEXT, "CASH_A", 20_000, "S0001"),  # after 48 hours
]


@pytest.mark.parametrize("reported_at", [at(10, "11:00"), at(13, "09:00")])
def test_the_longer_the_victim_waits_the_less_is_left(tmp_path, reported_at):
    """When the victim really reported makes no difference."""
    found = e3b.measure(make(tmp_path, LEAKING, [(1, reported_at)]))
    for rule in ("fifo", "proportional"):
        one = found[found["rule"] == rule]
        assert one["delay_h"].tolist() == [1, 6, 24, 72]
        assert one["recoverable_paise"].tolist() == [5_000_000, 4_000_000, 2_500_000, 500_000]
        assert one["recoverable_share"].tolist() == pytest.approx([1, 0.8, 0.5, 0.1])
        assert one["recoverable_right"].tolist() == pytest.approx([1, 1, 1, 1])


def test_only_the_victims_money_counts_as_saved(tmp_path):
    """CASE two days earlier: the freeze list has 41,000, and 40,000 of it is the victim's."""
    payments = [(ts - pd.Timedelta(days=2), *rest) for ts, *rest in CASE]
    found = e3b.measure(make(tmp_path, payments, [(1, at(10, "13:00"))]))
    fifo = found[(found["rule"] == "fifo") & (found["delay_h"] == 6)].iloc[0]
    assert fifo["recoverable_share"] == pytest.approx(41 / 50)
    assert fifo["saved_share"] == pytest.approx(40 / 50)


def test_nothing_is_saved_once_everything_is_gone(tmp_path):
    payments = [
        (at(10, "10:00"), VICTIM, OTHER, 5_000, "S0001"),
        (at(10, "20:00"), OTHER, "CASH_A", 5_000, "S0001"),
    ]
    found = e3b.measure(make(tmp_path, payments, [(1, at(10, "12:00"))]))
    fifo = found[found["rule"] == "fifo"]
    assert fifo["saved_share"].tolist() == [1, 1, 0, 0]
    assert fifo["recoverable_right"].isna().tolist() == [False, False, True, True]


def test_every_delay_is_about_the_same_complaints(tmp_path):
    """The second payment is less than 72 hours before the end, so it is left out everywhere."""
    payments = [
        (at(11, "23:59"), VICTIM, OTHER, 100, "S0001"),
        (at(12, "00:00"), VICTIM, OTHER, 200, "S0002"),
    ]
    reports = [(1, at(12, "06:00")), (2, at(12, "07:00"))]
    found = e3b.measure(make(tmp_path, payments, reports))
    assert found["complaints"].tolist() == [1] * 8
    assert found["stolen_paise"].tolist() == [10_000] * 8


def test_no_complaint_early_enough_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="72 hours before the end of the test days"):
        e3b.measure(make(tmp_path))


def test_the_result_file_of_e3b(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(e3, "SEEDS", (42, 43))
    make(tmp_path / "data/sim/level3_seed42", LEAKING, [(1, at(10, "12:00"))], seed=42)
    make(tmp_path / "data/sim/level3_seed43", LEAKING[:3], [(1, at(10, "12:00"))], seed=43)
    main(["E3b"])

    body = json.loads((tmp_path / "results/e3b.json").read_text(encoding="utf-8"))
    assert (body["exp"], body["level"], body["seeds"]) == ("e3b", 3, [42, 43])
    rules = ("fifo", "proportional")
    order = [(hours, rule) for hours in (1, 6, 24, 72) for rule in rules]
    assert [(row["delay_h"], row["rule"]) for row in body["rows"]] == order
    assert [(d["seed"], d["delay_h"], d["rule"]) for d in body["details"]] == [
        (seed, *pair) for seed in (42, 43) for pair in order
    ]
    last = body["rows"][-1]  # 5,000 is left with seed 42, and 40,000 with seed 43
    assert last["recoverable_paise"] == 2_250_000
    assert last["recoverable_share"] == pytest.approx(0.45)
