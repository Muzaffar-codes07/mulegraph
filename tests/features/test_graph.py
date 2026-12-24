import math
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

from mulegraph.features import account_features
from mulegraph.features.graph import snapshot
from mulegraph.io import FEATURE_COLUMNS

NOW = pd.Timestamp("2026-06-20 12:00")  # the checkpoint
WINDOW = pd.Timedelta(days=7)
MOMENT = pd.Timedelta(microseconds=1)

ACCOUNTS = pd.DataFrame(
    {
        "account_id": ["A000003", "A000001", "A000002", "CASH_A"],
        "bank_id": ["B", "A", "A", "A"],
        "opened_at": pd.Timestamp("2025-01-01"),
        "initial_balance_paise": 1_000_000,
    }
)


def ago(**parts) -> pd.Timestamp:
    return NOW - pd.Timedelta(**parts)


def pay(*rows: tuple[pd.Timestamp, str, str, int]) -> pd.DataFrame:
    """Payments from (time, from, to, rupees)."""
    payments = pd.DataFrame(rows, columns=["ts", "src_account", "dst_account", "rupees"])
    return payments.assign(amount_paise=payments.pop("rupees") * 100)


PAYMENTS = pay(
    (ago(days=3), "A000001", "A000002", 100),
    (ago(days=1), "A000001", "A000002", 300),
    (ago(hours=12), "A000002", "A000001", 50),
    (ago(hours=6), "A000002", "CASH_A", 200),
)


def edges(graph) -> dict[tuple[str, str], list[float]]:
    """What each edge carries, by the accounts it joins."""
    names = [(graph.account_ids[s], graph.account_ids[d]) for s, d in graph.edge_index.T.tolist()]
    return dict(zip(names, graph.edge_attr.tolist(), strict=True))


def test_snapshot_window():
    payments = pay(
        (NOW - WINDOW, "A000003", "A000001", 100),  # just too old
        (NOW - WINDOW + MOMENT, "A000001", "A000002", 100),
        (NOW, "A000002", "CASH_A", 100),  # at the checkpoint, so it counts
        (NOW + MOMENT, "A000002", "A000003", 100),  # in the future
    )
    graph = snapshot(payments, ACCOUNTS, NOW)
    assert set(edges(graph)) == {("A000001", "A000002"), ("A000002", "CASH_A")}
    assert graph.account_ids == ["A000001", "A000002", "CASH_A"]


def test_an_edge_joins_all_payments_in_one_direction():
    found = edges(snapshot(PAYMENTS, ACCOUNTS, NOW))
    assert set(found) == {
        ("A000001", "A000002"),
        ("A000002", "A000001"),
        ("A000002", "CASH_A"),
    }
    # Two payments, ₹400 in total, the first 3 days ago and the last 1 day ago.
    assert found["A000001", "A000002"] == pytest.approx([2, math.log1p(400), 3, 1])
    assert found["A000002", "A000001"] == pytest.approx([1, math.log1p(50), 0.5, 0.5])


def test_each_node_carries_the_features_of_its_account():
    graph = snapshot(PAYMENTS, ACCOUNTS, NOW)
    features = account_features(PAYMENTS, ACCOUNTS, NOW)
    assert graph.account_ids == features.index.tolist()
    assert graph.x.shape == (3, len(FEATURE_COLUMNS))
    known = features.notna().to_numpy()
    np.testing.assert_allclose(graph.x.numpy()[known], features.to_numpy()[known], rtol=1e-6)


def test_an_empty_dwell_time_becomes_the_whole_window():
    graph = snapshot(PAYMENTS, ACCOUNTS, NOW)
    dwell = graph.x[:, FEATURE_COLUMNS.index("dwell_median_min")].tolist()
    assert dwell[graph.account_ids.index("CASH_A")] == 7 * 24 * 60
    assert not graph.x.isnan().any()


def test_a_shorter_window_drops_older_payments_and_their_accounts():
    graph = snapshot(PAYMENTS, ACCOUNTS, NOW, window=pd.Timedelta(hours=8))
    assert set(edges(graph)) == {("A000002", "CASH_A")}
    assert graph.account_ids == ["A000002", "CASH_A"]


def test_a_window_longer_than_the_features_is_rejected():
    with pytest.raises(ValueError, match="7 days"):
        snapshot(PAYMENTS, ACCOUNTS, NOW, window=pd.Timedelta(days=8))


def test_no_payments_gives_an_empty_graph():
    graph = snapshot(PAYMENTS, ACCOUNTS, ago(days=5))
    assert graph.account_ids == []
    assert graph.x.shape == (0, len(FEATURE_COLUMNS))
    assert graph.edge_index.shape == (2, 0)
    assert graph.edge_attr.shape == (0, 4)


def test_the_account_features_do_not_need_pytorch():
    code = "import sys, mulegraph.features; sys.exit('torch' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0
