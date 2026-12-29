"""Expected values are worked out by hand from the definitions in #104."""

import math

import pandas as pd
import pytest

from mulegraph import io
from mulegraph.features import account_features
from mulegraph.features.__main__ import main

NOW = pd.Timestamp("2026-06-20 12:00")  # the checkpoint
WINDOW = pd.Timedelta(days=7)
MOMENT = pd.Timedelta(microseconds=1)

ACCOUNTS = pd.DataFrame(
    {
        "account_id": ["A000001", "A000002", "A000003", "A000004", "CASH_B"],
        "bank_id": ["A", "A", "B", "C", "B"],
        "persona": ["student", "salaried", "salaried", "elderly", "cash_sink"],
        "opened_at": pd.to_datetime(
            ["2026-06-10", "2025-01-01", "2025-01-01", "2026-01-01", "2020-01-01"]
        ),
        "initial_balance_paise": [100_000, 5_000_000, 5_000_000, 1_000_000, 0],
    }
)


def ago(**parts) -> pd.Timestamp:
    return NOW - pd.Timedelta(**parts)


def pay(*rows: tuple[pd.Timestamp, str, str, int]) -> pd.DataFrame:
    """Payments from (time, from, to, rupees)."""
    ts, src, dst, rupees = zip(*rows, strict=True)
    bank = ACCOUNTS.set_index("account_id")["bank_id"]
    return pd.DataFrame(
        {
            "txn_id": range(1, len(rows) + 1),
            "ts": pd.Series(ts, dtype="datetime64[us]"),
            "src_account": src,
            "dst_account": dst,
            "amount_paise": [r * 100 for r in rupees],
            "channel": "P2P",
            "src_bank": bank[list(src)].to_numpy(),
            "dst_bank": bank[list(dst)].to_numpy(),
        }
    )


# A000001 behaves like a mule: money arrives from two accounts and most of it leaves fast.
MULE = pay(
    (ago(days=9), "A000004", "A000001", 500),
    (ago(hours=3), "A000002", "A000001", 20_000),
    (ago(hours=2), "A000004", "A000001", 10_000),
    (ago(hours=1, minutes=30), "A000001", "A000003", 25_123),
    (ago(hours=1), "A000001", "CASH_B", 4_000),
)


@pytest.mark.parametrize(
    ("feature", "value"),
    [
        ("in_count_24h", 2),
        ("out_count_24h", 2),
        ("in_amt_24h", math.log1p(30_000)),
        ("out_amt_24h", math.log1p(29_123)),
        ("in_amt_7d", math.log1p(30_000)),
        ("out_amt_7d", math.log1p(29_123)),
        ("pass_through_24h", 29_123 / 30_000),
        ("dwell_median_min", 60),  # 90 minutes for the first payment in, 30 for the second
        ("new_senders_24h", 1),  # A000004 also paid 9 days ago
        ("uniq_cp_7d", 4),
        ("fan_in_7d", 2),
        ("fan_out_7d", 2),
        ("night_share_7d", 0),
        ("round_share_7d", 3 / 4),
        ("account_age_days", 10.5),
        ("cross_bank_share_7d", 3 / 4),  # all but A000002
    ],
)
def test_a_mule_like_account(feature, value):
    features = account_features(MULE, ACCOUNTS, NOW)
    assert features.loc["A000001", feature] == pytest.approx(value)


# Not the same number in as out, and not the same in the last 24 hours as in the last 7 days.
SHOPPER = pay(
    (ago(days=8), "A000004", "A000003", 900),
    (ago(days=2), "A000003", "A000004", 700),
    (ago(days=1), "A000002", "A000003", 2_500),  # just too old for the last 24 hours
    (ago(hours=5), "A000002", "A000003", 1_000),
    (ago(hours=4), "A000003", "CASH_B", 300),
    (ago(hours=3), "A000003", "A000001", 200),
)


@pytest.mark.parametrize(
    ("feature", "value"),
    [
        ("in_count_24h", 1),
        ("out_count_24h", 2),
        ("in_amt_24h", math.log1p(1_000)),
        ("out_amt_24h", math.log1p(500)),
        ("in_amt_7d", math.log1p(3_500)),
        ("out_amt_7d", math.log1p(1_200)),
        ("pass_through_24h", 0.5),
        ("new_senders_24h", 0),  # A000002 also paid exactly 24 hours ago
        ("uniq_cp_7d", 4),
        ("fan_in_7d", 1),
        ("fan_out_7d", 3),
    ],
)
def test_in_and_out_and_a_day_and_a_week_are_not_mixed_up(feature, value):
    features = account_features(SHOPPER, ACCOUNTS, NOW)
    assert features.loc["A000003", feature] == pytest.approx(value)


@pytest.mark.parametrize(
    ("feature", "value"),
    [
        ("night_share_7d", 1),
        ("round_share_7d", 1),
        ("cross_bank_share_7d", 1),
        ("pass_through_24h", 1_000),  # nothing came in, so it counts as one rupee
    ],
)
def test_an_account_with_a_single_payment(feature, value):
    payments = pay((NOW.normalize() + pd.Timedelta(hours=2), "A000002", "A000003", 1_000))
    features = account_features(payments, ACCOUNTS, NOW)
    assert features.loc["A000002", feature] == value


def test_columns_match_the_contract():
    features = account_features(MULE, ACCOUNTS, NOW)
    assert tuple(features.columns) == io.FEATURE_COLUMNS
    assert features.index.name == "account_id"
    assert (features.dtypes == "float64").all()


def test_features_no_future_data():
    future = pay(
        (NOW + MOMENT, "A000001", "A000002", 90_000),
        (NOW + pd.Timedelta(days=2), "A000003", "A000001", 70_000),
    )
    with_future = pd.concat([future, MULE], ignore_index=True)
    pd.testing.assert_frame_equal(
        account_features(with_future, ACCOUNTS, NOW), account_features(MULE, ACCOUNTS, NOW)
    )


def test_a_row_for_each_account_active_in_the_last_7_days():
    payments = pay(
        (NOW - WINDOW, "A000001", "A000002", 100),  # just too old
        (NOW - WINDOW + MOMENT, "A000003", "A000004", 100),
        (NOW, "A000003", "CASH_B", 100),  # at the checkpoint, so it counts
    )
    features = account_features(payments, ACCOUNTS, NOW)
    assert set(features.index) == {"A000003", "A000004", "CASH_B"}
    assert features.loc["CASH_B", "in_count_24h"] == 1


def test_no_payments_gives_no_rows():
    features = account_features(MULE, ACCOUNTS, ago(days=10))
    assert features.empty
    assert tuple(features.columns) == io.FEATURE_COLUMNS


def test_an_unknown_account_is_rejected():
    with pytest.raises(ValueError, match=r"not in accounts: \['A000004'\]"):
        account_features(MULE, ACCOUNTS[ACCOUNTS["account_id"] != "A000004"], NOW)


def test_dwell_is_empty_when_money_never_left():
    features = account_features(MULE, ACCOUNTS, NOW)
    assert math.isnan(features.loc["A000003", "dwell_median_min"])


def test_money_that_leaves_at_the_same_moment_waited_no_time():
    payments = pay(
        (ago(hours=2), "A000003", "A000004", 100),
        (ago(hours=2), "A000002", "A000003", 100),
    )
    assert account_features(payments, ACCOUNTS, NOW).loc["A000003", "dwell_median_min"] == 0


def test_dwell_ignores_money_sent_before_any_came_in():
    payments = pay(
        (ago(hours=5), "A000002", "A000003", 100),
        (ago(hours=4), "A000004", "A000002", 100),
    )
    features = account_features(payments, ACCOUNTS, NOW)
    assert math.isnan(features.loc["A000002", "dwell_median_min"])


@pytest.mark.parametrize(("quiet", "new"), [({"days": 30}, 1), ({"days": 29, "hours": 23}, 0)])
def test_a_sender_is_new_again_after_30_quiet_days(quiet, new):
    day_ago = ago(days=1)
    payments = pay(
        (day_ago - pd.Timedelta(**quiet), "A000002", "A000003", 100),
        (NOW, "A000002", "A000003", 100),
    )
    assert account_features(payments, ACCOUNTS, NOW).loc["A000003", "new_senders_24h"] == new


def test_night_is_midnight_up_to_5_am():
    midnight = NOW.normalize()
    payments = pay(
        (midnight - MOMENT, "A000002", "A000003", 100),
        (midnight, "A000002", "A000003", 100),
        (midnight + pd.Timedelta(hours=5) - MOMENT, "A000002", "A000003", 100),
        (midnight + pd.Timedelta(hours=5), "A000002", "A000003", 100),
    )
    assert account_features(payments, ACCOUNTS, NOW).loc["A000002", "night_share_7d"] == 0.5


def dormant(account: str, *rows) -> float:
    return account_features(pay(*rows), ACCOUNTS, NOW).loc[account, "dormant_days_before"]


def test_dormancy_is_the_longest_quiet_gap_before_the_window():
    days = dormant(
        "A000002",
        (ago(days=19), "A000002", "A000003", 100),
        (ago(days=16), "A000002", "A000003", 100),
        (ago(days=8), "A000002", "A000003", 100),
        (ago(hours=1), "A000002", "A000003", 100),
    )
    assert days == pytest.approx(8)


def test_a_payment_just_before_the_window_ends_the_quiet_time():
    days = dormant(
        "A000002",
        (ago(days=10), "A000002", "A000003", 100),
        (ago(days=7, hours=12), "A000002", "A000003", 100),
        (ago(hours=1), "A000002", "A000003", 100),
    )
    assert days == pytest.approx(2.5)


def test_dormancy_looks_back_at_most_90_days():
    days = dormant(
        "A000002",
        (ago(days=120), "A000003", "A000004", 100),
        (ago(hours=1), "A000002", "A000003", 100),
    )
    assert days == pytest.approx(90)


def test_quiet_time_before_the_data_starts_is_not_dormancy():
    days = dormant(
        "A000002",
        (ago(days=9), "A000003", "A000004", 100),  # the first payment in the data
        (ago(hours=1), "A000002", "A000003", 100),
    )
    assert days == pytest.approx(2)


def test_quiet_time_before_the_account_opened_is_not_dormancy():
    days = dormant(
        "A000001",
        (ago(days=19), "A000003", "A000004", 100),
        (ago(hours=1), "A000001", "A000003", 100),
    )
    assert days == pytest.approx(3.5)  # it opened 10.5 days ago


def test_no_dormancy_when_the_data_starts_inside_the_window():
    assert dormant("A000002", (ago(hours=1), "A000002", "A000003", 100)) == 0


def test_balance_ratio_compares_with_the_average_since_the_data_starts():
    payments = pay(
        (ago(days=10), "A000002", "A000003", 100),
        (ago(days=1), "A000003", "A000004", 30_000),
    )
    ratio = account_features(payments, ACCOUNTS, NOW).loc["A000004", "balance_ratio"]
    assert ratio == pytest.approx(40_000 / ((10_000 * 9 + 40_000 * 1) / 10))


def test_balance_ratio_averages_over_at_most_30_days():
    start = pd.Timestamp("2026-06-01")
    payments = pay(
        (start, "A000002", "A000003", 100),
        (start + pd.Timedelta(days=5), "A000003", "A000004", 10_000),
        (start + pd.Timedelta(days=39), "A000003", "A000004", 20_000),
    )
    features = account_features(payments, ACCOUNTS, start + pd.Timedelta(days=40))
    expected = 40_000 / ((20_000 * 29 + 40_000 * 1) / 30)
    assert features.loc["A000004", "balance_ratio"] == pytest.approx(expected)


@pytest.mark.parametrize(
    ("data_starts", "opened"),
    [(ago(hours=12), ago(days=100)), (ago(days=3), ago(hours=12))],
    ids=["the data starts today", "the account opened today"],
)
def test_balance_ratio_of_an_account_seen_for_half_a_day(data_starts, opened):
    accounts = ACCOUNTS.assign(
        opened_at=ACCOUNTS["opened_at"].mask(ACCOUNTS["account_id"] == "A000004", opened)
    )
    payments = pay(
        (data_starts, "A000002", "A000003", 100),
        (ago(hours=6), "A000003", "A000004", 10_000),
    )
    ratio = account_features(payments, accounts, NOW).loc["A000004", "balance_ratio"]
    assert ratio == pytest.approx(20_000 / 15_000)  # 10,000 for 6 hours, then 20,000 for 6


def test_balance_ratio_when_the_data_starts_at_the_checkpoint():
    payments = pay((NOW, "A000003", "A000004", 10_000))
    assert account_features(payments, ACCOUNTS, NOW).loc["A000004", "balance_ratio"] == 1


def test_balance_ratio_never_divides_by_less_than_a_rupee():
    payments = pay(
        (ago(days=2), "A000002", "A000003", 100),
        (NOW, "A000002", "CASH_B", 500),  # it was empty until now
    )
    assert account_features(payments, ACCOUNTS, NOW).loc["CASH_B", "balance_ratio"] == 500


def test_build_writes_every_hour_of_the_dataset(tmp_path):
    complaints = pd.DataFrame(
        {
            "complaint_id": ["C0001"],
            "victim_account": ["A000002"],
            "txn_id": [2],
            "amount_paise": [2_000_000],
            "reported_at": [NOW],
        }
    )
    io.write_table(ACCOUNTS, tmp_path, io.ACCOUNTS)
    io.write_table(MULE, tmp_path, io.PAYMENTS)
    io.write_table(complaints, tmp_path, io.COMPLAINTS)
    io.Meta(3, 42, "2026-06-20T00:00:00", "2026-06-21T00:00:00", 5, 5, 0, "test").write(tmp_path)

    main(["build", "--data", str(tmp_path)])

    built = io.read_table(tmp_path, io.FEATURES)
    hours = pd.date_range("2026-06-20 01:00", "2026-06-21 00:00", freq="h")
    # A000001 was last paid 9 days ago, so its rows start with the 09:00 payment.
    mule = built[built["account_id"] == "A000001"].set_index("checkpoint_ts")
    assert mule.index.tolist() == hours[hours >= ago(hours=3)].tolist()
    expected = account_features(MULE, ACCOUNTS, NOW).loc["A000001"]
    pd.testing.assert_series_equal(
        mule.loc[NOW, list(io.FEATURE_COLUMNS)].astype("float64"), expected, check_names=False
    )
