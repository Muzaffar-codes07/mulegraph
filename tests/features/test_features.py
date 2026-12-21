"""Per-account features and graph snapshots (04 TRD, FR-ML-01 and FR-ML-02)."""

import math

import numpy as np
import pandas as pd
import pytest

from mulegraph.features import account_features, snapshot
from mulegraph.io import FEATURE_COLUMNS

C = pd.Timestamp("2026-06-20 12:00")  # the checkpoint
H = pd.Timedelta(hours=1)
D = pd.Timedelta(days=1)


def accounts() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "account_id": ["A000001", "A000002", "A000003", "A000004", "A000005", "CASH_B"],
            "bank_id": ["A", "A", "B", "A", "C", "B"],
            "persona": ["student", "salaried", "salaried", "elderly", "merchant", "cash_sink"],
            "opened_at": pd.to_datetime(
                ["2026-06-10", "2025-01-01", "2025-01-01", "2026-01-01", "2024-01-01", "2020-01-01"]
            ),
            "initial_balance_paise": [100_000, 5_000_000, 5_000_000, 1_000_000, 0, 0],
        }
    )


def payments(rows: list[tuple[pd.Timestamp, str, str, int]]) -> pd.DataFrame:
    bank = accounts().set_index("account_id")["bank_id"]
    src = [r[1] for r in rows]
    dst = [r[2] for r in rows]
    return pd.DataFrame(
        {
            "txn_id": np.arange(1, len(rows) + 1, dtype="int64"),
            "ts": pd.to_datetime([r[0] for r in rows]).astype("datetime64[us]"),
            "src_account": src,
            "dst_account": dst,
            "amount_paise": np.array([r[3] for r in rows], dtype="int64"),
            "channel": ["P2P"] * len(rows),
            "src_bank": bank.reindex(src).tolist(),
            "dst_bank": bank.reindex(dst).tolist(),
        }
    )


# A000001 is a mule-like account: money in from two accounts, then most of it out fast.
MULE_DAY = payments(
    [
        (C - 20 * D, "A000004", "A000001", 50_000),  # 30 days before the last 24 h
        (C - 3 * H, "A000002", "A000001", 2_000_000),  # ₹20,000 from a new sender
        (C - 2 * H, "A000004", "A000001", 1_000_000),  # ₹10,000 from a sender seen before
        (C - 2 * H + 30 * pd.Timedelta(minutes=1), "A000001", "A000003", 2_512_300),  # ₹25,123
        (C - 1 * H, "A000001", "CASH_B", 400_000),
        (C - 3 * D, "A000005", "A000002", 12_345),  # A000002 is active, A000001 is not involved
    ]
)


def test_feature_columns_match_the_contract():
    f = account_features(MULE_DAY, accounts(), C)
    assert f.columns.tolist() == list(FEATURE_COLUMNS)
    assert f.index.name == "account_id"


def test_mule_like_account_features():
    f = account_features(MULE_DAY, accounts(), C).loc["A000001"]
    assert f.in_count_24h == 2
    assert f.out_count_24h == 2
    assert f.in_amt_24h == pytest.approx(math.log1p(30_000))
    assert f.out_amt_24h == pytest.approx(math.log1p(29_123))
    assert f.pass_through_24h == pytest.approx(29_123 / 30_000)
    # In at -3h, next out at -1h30 (90 min); in at -2h, next out at -1h30 (30 min).
    assert f.dwell_median_min == pytest.approx(60)
    assert f.new_senders_24h == 1  # A000004 paid it 20 days ago
    assert f.uniq_cp_7d == 4
    assert f.fan_in_7d == 2
    assert f.fan_out_7d == 2
    assert f.night_share_7d == 0
    assert f.round_share_7d == pytest.approx(3 / 4)  # ₹4,000, ₹10,000 and ₹20,000 are round
    assert f.account_age_days == pytest.approx(10.5)
    assert f.cross_bank_share_7d == pytest.approx(2 / 4)  # A000003 and CASH_B are at bank B


def test_dwell_is_empty_when_money_never_left():
    f = account_features(MULE_DAY, accounts(), C)
    assert math.isnan(f.loc["A000003", "dwell_median_min"])


def test_only_accounts_active_in_the_last_7_days_get_a_row():
    f = account_features(MULE_DAY, accounts(), C)
    assert f.index.tolist() == ["A000001", "A000002", "A000003", "A000004", "A000005", "CASH_B"]
    quiet = MULE_DAY[MULE_DAY.ts > C - 2 * D]
    assert "A000005" not in account_features(quiet, accounts(), C).index


def test_dormant_days_before_the_window():
    w = C - 7 * D  # the window starts here
    p = payments(
        [
            (w - 80 * D, "A000002", "A000003", 10_000),
            (w - 20 * D, "A000002", "A000003", 10_000),
            (C - H, "A000002", "A000003", 10_000),
        ]
    )
    f = account_features(p, accounts(), C)
    # Activity at -80 d and -20 d before the window: the longest gap is the 60 days between them.
    assert f.loc["A000002", "dormant_days_before"] == pytest.approx(60)


def test_dormancy_counts_only_from_the_opening_date():
    # The data starts on 1 June. A000001 opened on 10 June, 3.5 days before the window starts,
    # and was quiet until the window.
    p = payments(
        [
            (pd.Timestamp("2026-06-01"), "A000003", "A000004", 10_000),
            (C - H, "A000001", "A000002", 10_000),
        ]
    )
    w = C - 7 * D
    expected = (w - pd.Timestamp("2026-06-10")) / D
    assert account_features(p, accounts(), C).loc["A000001", "dormant_days_before"] == (
        pytest.approx(max(expected, 0))
    )


def test_quiet_before_the_data_starts_is_not_dormancy():
    # The first payment in the data is 2 days before the window; A000002 has been busy since.
    w = C - 7 * D
    p = payments(
        [
            (w - 2 * D, "A000003", "A000004", 10_000),
            (w - 1 * D, "A000002", "A000003", 10_000),
            (C - H, "A000002", "A000003", 10_000),
        ]
    )
    assert account_features(p, accounts(), C).loc["A000002", "dormant_days_before"] == (
        pytest.approx(1)
    )


def test_balance_ratio():
    # A000004 holds ₹10,000 for 29 days, then ₹40,000 for the last day.
    p = payments([(C - D, "A000003", "A000004", 3_000_000)])
    f = account_features(p, accounts(), C)
    average = (1_000_000 * 29 + 4_000_000 * 1) / 30
    assert f.loc["A000004", "balance_ratio"] == pytest.approx(4_000_000 / average)


def test_night_share():
    night = C.normalize() - pd.Timedelta(hours=22)  # 02:00 the previous day
    p = payments([(night, "A000002", "A000003", 1_000), (C - H, "A000002", "A000003", 1_000)])
    assert account_features(p, accounts(), C).loc["A000002", "night_share_7d"] == 0.5


def test_features_no_future_data():
    future = payments(
        [
            (C + pd.Timedelta(microseconds=1), "A000001", "A000005", 9_999_900),
            (C + 2 * D, "A000003", "A000001", 7_000_000),
            (C + 3 * D, "A000005", "A000004", 123_400),
        ]
    )
    future["txn_id"] += 100
    before = account_features(MULE_DAY, accounts(), C)
    after = account_features(pd.concat([MULE_DAY, future], ignore_index=True), accounts(), C)
    pd.testing.assert_frame_equal(before, after)


def test_a_payment_exactly_at_the_checkpoint_counts():
    p = payments([(C, "A000002", "A000003", 10_000)])
    assert account_features(p, accounts(), C).loc["A000003", "in_count_24h"] == 1


def test_no_payments_gives_an_empty_frame():
    f = account_features(MULE_DAY.iloc[:0], accounts(), C)
    assert f.empty
    assert f.columns.tolist() == list(FEATURE_COLUMNS)


def test_snapshot_window():
    w = C - 7 * D
    p = payments(
        [
            (w, "A000004", "A000005", 10_000),  # exactly 7 days before: outside
            (w + pd.Timedelta(microseconds=1), "A000002", "A000003", 10_000),
            (C - H, "A000002", "A000003", 30_000),
            (C, "A000003", "A000001", 50_000),  # at the checkpoint: inside
            (C + pd.Timedelta(microseconds=1), "A000001", "CASH_B", 50_000),  # future: outside
        ]
    )
    g = snapshot(p, accounts(), C)
    edges = {(g.account_ids[s], g.account_ids[d]) for s, d in g.edge_index.t().tolist()}
    assert edges == {("A000002", "A000003"), ("A000003", "A000001")}
    assert g.account_ids == ["A000001", "A000002", "A000003"]

    i = [g.account_ids[s] for s in g.edge_index[0].tolist()].index("A000002")
    count, log_amount, first_h, last_h = g.edge_attr[i].tolist()
    assert count == 2
    assert log_amount == pytest.approx(math.log1p(400), rel=1e-6)  # ₹100 + ₹300
    assert first_h == pytest.approx(7 * 24, rel=1e-6)
    assert last_h == pytest.approx(1, rel=1e-6)


def test_snapshot_nodes_carry_their_features():
    g = snapshot(MULE_DAY, accounts(), C)
    f = account_features(MULE_DAY, accounts(), C)
    assert g.account_ids == f.index.tolist()
    assert tuple(g.x.shape) == (len(f), len(FEATURE_COLUMNS))
    assert not g.x.isnan().any()  # a missing dwell time becomes the full window


def test_empty_snapshot():
    g = snapshot(MULE_DAY.iloc[:0], accounts(), C)
    assert tuple(g.x.shape) == (0, len(FEATURE_COLUMNS))
    assert tuple(g.edge_index.shape) == (2, 0)
    assert tuple(g.edge_attr.shape) == (0, 4)
