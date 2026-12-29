"""Amounts in these tests are rupees. The helpers turn them into paise and back."""

import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from mulegraph.trace import Complaint, TraceResult, trace

START = {"VICTIM": 60_000, "M1": 1_000, "M2": 0, "M3": 500, "M4": 100, "FRIEND": 9_000}


def at(time: str) -> pd.Timestamp:
    return pd.Timestamp(f"2026-07-04 {time}")


def pay(*rows: tuple) -> pd.DataFrame:
    """Payments from (time, from, to, rupees) with an optional channel."""
    rows = [(*row, "P2P")[:5] for row in rows]
    table = pd.DataFrame(rows, columns=["ts", "src_account", "dst_account", "rupees", "channel"])
    return table.assign(
        txn_id=range(1, len(table) + 1),
        ts=[at(t) if isinstance(t, str) else t for t in table["ts"]],
        amount_paise=table["rupees"] * 100,
        dst_bank="Bank of " + table["dst_account"],
    )


def run(payments: pd.DataFrame, reported: str | pd.Timestamp, **options) -> TraceResult:
    """Trace the first payment, with the balances every account has at that time."""
    as_of = at(reported) if isinstance(reported, str) else reported
    past = payments[payments["ts"] <= as_of]
    names = pd.unique(payments[["src_account", "dst_account"]].to_numpy().ravel())
    balances = pd.Series({name: START.get(name, 0) * 100 for name in names})
    balances = balances.add(past.groupby("dst_account")["amount_paise"].sum(), fill_value=0)
    balances = balances.sub(past.groupby("src_account")["amount_paise"].sum(), fill_value=0)
    first = payments.iloc[0]
    complaint = Complaint(first["dst_account"], first["ts"], int(first["amount_paise"]), as_of)
    return trace(complaint, payments, balances.astype("int64"), **options)


def held(result: TraceResult) -> dict[str, float]:
    return (result.freeze_list.set_index("account_id")["tainted_held"] / 100).to_dict()


def total(result: TraceResult) -> int:
    return int(result.freeze_list["tainted_held"].sum()) + result.lost_to_cashout + result.untraced


CASE = pay(
    ("10:00", "VICTIM", "M1", 50_000),
    ("10:20", "M1", "M2", 30_000),  # M1's own 1,000 goes first, then 29,000 stolen
    ("10:30", "M1", "M3", 20_000),  # all stolen, and 1,000 stolen stays with M1
    ("11:00", "FRIEND", "M2", 5_000),
    ("11:10", "M2", "CASH_A", 10_000),  # the clean 1,000 from M1, then 9,000 stolen
    ("11:20", "M2", "M4", 22_000),  # the last 20,000 stolen, then 2,000 from the friend
    ("11:30", "M3", "SHOP", 4_000, "P2M"),  # M3's own 500, then 3,500 stolen
    ("12:00", "M4", "CASH_A", 15_000),  # M4's own 100, then 14,900 stolen
)


def test_fifo_on_toy_case():
    result = run(CASE, "13:00")
    edges = [
        (e.src, e.dst, e.amount / 100, e.tainted / 100, e.hop) for e in result.edges.itertuples()
    ]
    assert edges == [
        ("M1", "M2", 30_000, 29_000, 1),
        ("M1", "M3", 20_000, 20_000, 1),
        ("M2", "CASH_A", 10_000, 9_000, 2),
        ("M2", "M4", 22_000, 20_000, 2),
        ("M3", "SHOP", 4_000, 3_500, 2),
        ("M4", "CASH_A", 15_000, 14_900, 3),
    ]
    assert result.lost_to_cashout == (9_000 + 3_500 + 14_900) * 100
    assert result.untraced == 0
    assert total(result) == 50_000 * 100


def test_proportional_on_toy_case():
    """In paise, because the shares are not whole rupees."""
    result = run(CASE, "13:00", rule="proportional")
    edges = [(e.src, e.dst, e.amount, e.tainted, e.hop) for e in result.edges.itertuples()]
    assert edges == [
        ("M1", "M2", 3_000_000, 2_941_176, 1),  # 5,000,000 of M1's 5,100,000 is stolen
        ("M1", "M3", 2_000_000, 1_960_784, 1),  # 2,058,824 of 2,100,000
        ("M2", "CASH_A", 1_000_000, 840_336, 2),  # 2,941,176 of 3,500,000, with the friend's money
        ("M2", "M4", 2_200_000, 1_848_739, 2),  # 2,100,840 of 2,500,000
        ("M3", "SHOP", 400_000, 382_592, 2),  # 1,960,784 of 2,050,000
        ("M4", "CASH_A", 1_500_000, 1_254_800, 3),  # 1,848,739 of 2,210,000
    ]
    freeze = result.freeze_list
    assert dict(zip(freeze["account_id"], freeze["tainted_held"], strict=True)) == {
        "M3": 1_578_192,
        "M4": 593_939,
        "M2": 252_101,
        "M1": 98_040,
    }
    assert result.lost_to_cashout == 840_336 + 382_592 + 1_254_800
    assert total(result) == 50_000 * 100


def test_proportional_uses_the_balance_at_each_payment():
    payments = pay(
        ("10:00", "VICTIM", "M1", 3_000),  # M1 has 1,000 of its own: 3 in 4 rupees are stolen
        ("10:10", "M1", "M2", 2_000),
        ("10:20", "FRIEND", "M1", 1_000),  # now 1,500 of 3,000
        ("10:30", "M1", "M3", 1_000),
    )
    result = run(payments, "11:00", rule="proportional")
    assert (result.edges["tainted"] / 100).tolist() == [1_500, 500]
    assert held(result) == {"M2": 1_500, "M1": 1_000, "M3": 500}


def test_proportional_stops_following_only_the_part_that_waited_too_long():
    start = pd.Timestamp("2026-07-04 10:00")
    day = pd.Timedelta(days=1)
    payments = pay(
        (start, "VICTIM", "M2", 1_000),
        (start + day, "M2", "FRIEND", 500),
        (start + 6 * day, "FRIEND", "M2", 1_900),  # 100 of it is stolen: 500 of the 9,500 it has
        (start + 8 * day, "M2", "M3", 1_200),  # half of M2's 2,400
    )
    result = run(payments, start + 9 * day, rule="proportional")
    assert result.untraced == 250_00  # half of the 500 that never left M2
    assert result.edges["tainted"].tolist() == [500_00, 100_00, 50_00]
    assert held(result) == {"FRIEND": 400, "M2": 300, "M3": 50}


def test_proportional_handles_money_going_back_and_forth():
    times = pd.date_range(at("10:01"), periods=400, freq="min")
    trips = [
        (time, *ends, 700)
        for time, ends in zip(times, [("M2", "M4"), ("M4", "M2")] * 200, strict=True)
    ]
    result = run(pay(("10:00", "VICTIM", "M2", 1_000), *trips), "23:00", rule="proportional")
    assert total(result) == 1_000_00
    assert list(held(result)) == ["M2", "M4"]


def test_proportional_sends_on_only_stolen_money_when_there_is_no_other():
    """Three payments, because a rounding mistake of one paisa only shows after a few."""
    payments = pay(
        ("10:00", "VICTIM", "M2", 1_000),
        ("10:10", "M2", "A", 300),
        ("10:20", "M2", "B", 300),
        ("10:30", "M2", "C", 300),
    )
    result = run(payments, "11:00", rule="proportional")
    assert result.edges["tainted"].tolist() == [300_00] * 3


def test_freeze_list_amounts():
    freeze = run(CASE, "13:00").freeze_list
    rows = [tuple(row) for row in freeze.itertuples(index=False)]
    # Largest first. M2 still has 3,000, but that is the friend's money.
    assert rows == [
        ("M3", "Bank of M3", 16_500_00, 16_500_00),
        ("M4", "Bank of M4", 5_100_00, 5_100_00),
        ("M1", "Bank of M1", 1_000_00, 1_000_00),
    ]


def test_equal_amounts_are_listed_by_account_id():
    payments = pay(
        ("10:00", "VICTIM", "M2", 1_000),
        ("10:10", "M2", "C", 400),
        ("10:20", "M2", "B", 400),
    )
    freeze = run(payments, "11:00").freeze_list
    assert freeze["account_id"].to_dict() == {0: "B", 1: "C", 2: "M2"}


@pytest.mark.parametrize("rule", ["fifo", "proportional"])
@pytest.mark.parametrize("reported", ["10:20", "11:15", "11:59"])
def test_trace_respects_as_of(reported, rule):
    """Later payments change nothing, not even when they are in the table."""
    result = run(CASE, reported, rule=rule)
    known = run(CASE[CASE["ts"] <= at(reported)], reported, rule=rule)
    assert (result.edges["ts"] <= at(reported)).all()
    pd.testing.assert_frame_equal(result.edges, known.edges)
    pd.testing.assert_frame_equal(result.freeze_list, known.freeze_list)
    assert total(result) == 50_000 * 100


def test_nothing_has_moved_yet():
    result = run(CASE, "10:05")
    assert result.edges.empty
    assert held(result) == {"M1": 50_000}


def test_a_stolen_payment_to_a_shop_is_gone_at_once():
    result = run(pay(("10:00", "VICTIM", "SHOP", 700, "P2M")), "11:00")
    assert result.freeze_list.empty
    assert result.lost_to_cashout == 700_00


def test_money_spent_at_a_shop_is_not_also_held_by_the_shop():
    payments = pay(
        ("10:00", "VICTIM", "M2", 1_000),
        ("10:10", "M2", "SHOP", 300),  # an ordinary transfer, so the shop holds it
        ("10:20", "M2", "SHOP", 200, "P2M"),
    )
    result = run(payments, "11:00")
    assert held(result) == {"M2": 500, "SHOP": 300}
    assert total(result) == 1_000_00


def test_money_past_the_last_hop_is_untraced():
    result = run(CASE, "13:00", max_hops=2)
    assert result.edges["hop"].max() == 2
    assert result.untraced == 14_900_00
    assert held(result) == {"M3": 16_500, "M4": 5_100, "M1": 1_000}
    assert total(result) == 50_000 * 100


def test_money_is_followed_for_four_hops_unless_told_otherwise():
    names = ["VICTIM", "A", "B", "C", "D", "E", "F"]  # A is hop 0, so E is hop 4
    moves = zip(names, names[1:], strict=False)
    result = run(pay(*[(f"10:{i:02}", *move, 1_000) for i, move in enumerate(moves)]), "11:00")
    assert result.edges["dst"].tolist() == ["B", "C", "D", "E"]
    assert result.untraced == 1_000_00


def test_money_that_waits_longer_than_the_window_is_untraced():
    start = pd.Timestamp("2026-07-04 10:00")
    week = pd.Timedelta(days=7)
    payments = pay(
        (start, "VICTIM", "M2", 1_000),
        (start + week, "M2", "M3", 300),
        (start + week + pd.Timedelta(minutes=1), "M2", "M4", 200),
    )
    result = run(payments, start + 2 * week)
    assert result.edges["dst"].tolist() == ["M3"]
    assert result.untraced == 200_00
    assert held(result) == {"M2": 500, "M3": 300}


def test_payments_in_the_same_minute_follow_their_order():
    payments = pay(
        ("10:00", "VICTIM", "M2", 1_000),
        ("10:00", "M2", "M4", 600),
        ("10:00", "M4", "M3", 700),  # M4's own 100, then the 600
    )
    shuffled = payments.iloc[[0, 2, 1]]
    assert held(run(shuffled, "11:00")) == {"M3": 600, "M2": 400}


def test_money_that_comes_back_is_counted_once():
    payments = pay(
        ("10:00", "VICTIM", "M2", 1_000),
        ("10:10", "M2", "M4", 1_000),
        ("10:20", "M4", "M2", 1_100),
    )
    result = run(payments, "11:00")
    assert held(result) == {"M2": 1_000}
    assert total(result) == 1_000_00


def test_the_reported_payment_is_not_mixed_up_with_others_of_the_same_minute():
    payments = pay(
        ("10:00", "FRIEND", "M3", 1_000),  # the same amount to someone else
        ("10:00", "FRIEND", "M2", 400),  # another amount to the same account
        ("10:00", "VICTIM", "M2", 1_000),
    )
    assert held(run(payments.iloc[[2, 0, 1]], "11:00")) == {"M2": 1_000}


def test_a_payment_that_does_not_exist_is_rejected():
    complaint = Complaint("M1", at("09:00"), 100, at("13:00"))
    with pytest.raises(ValueError, match="reported payment"):
        trace(complaint, CASE, pd.Series(dtype="int64"))


@pytest.mark.parametrize("rule", ["fifo", "proportional"])
@pytest.mark.parametrize(
    ("payments", "account"),
    [
        # M4 received 300 and has 0 now, so it would have had -300 before.
        (pay(("10:00", "VICTIM", "M2", 100), ("10:10", "M2", "M4", 300)), "M4"),
        # M2 has 0 before and after, but it spent 200 that it only received later.
        (
            pay(
                ("10:00", "VICTIM", "M2", 100),
                ("10:10", "M2", "CASH_A", 300, "ATM_CASHOUT"),
                ("10:20", "FRIEND", "M2", 200),
            ),
            "M2",
        ),
    ],
)
def test_balances_that_do_not_fit_the_payments_are_rejected(payments, account, rule):
    complaint = Complaint("M2", at("10:00"), 100_00, at("13:00"))
    balances = pd.Series(0, index=["VICTIM", "M2", "M4", "FRIEND", "CASH_A"])
    with pytest.raises(ValueError, match=account):
        trace(complaint, payments, balances, rule=rule)


def test_an_unknown_rule_is_rejected():
    with pytest.raises(ValueError, match="lifo"):
        run(CASE, "13:00", rule="lifo")


# Who pays (only the first five accounts), who receives, and what percentage of the balance.
@pytest.mark.parametrize("rule", ["fifo", "proportional"])
@given(moves=st.lists(st.tuples(st.integers(0, 4), st.integers(0, 6), st.integers(1, 100))))
def test_stolen_money_always_adds_up(moves, rule):
    """Stolen = held + cashed out + untraced, for any payments the balances allow."""
    names = ["M1", "M2", "M3", "M4", "FRIEND", "SHOP", "CASH_A"]
    money = {name: START.get(name, 0) for name in names}
    rows = [(at("10:00"), "VICTIM", "M1", 5_000)]
    money["M1"] += 5_000
    for i, (src, dst, share) in enumerate(moves):
        amount = money[names[src]] * share // 100
        if src != dst and amount:
            money[names[src]] -= amount
            money[names[dst]] += amount
            channel = "P2M" if names[dst] == "SHOP" else "P2P"
            time = at("10:00") + pd.Timedelta(minutes=i // 2)
            rows.append((time, names[src], names[dst], amount, channel))
    result = run(pay(*rows), "23:00", rule=rule, max_hops=2)
    assert total(result) == 5_000_00
    assert (result.freeze_list["recoverable"] == result.freeze_list["tainted_held"]).all()
