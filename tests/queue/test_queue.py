"""The alert queue rule (04 TRD). Metrics, the API and replay all use this one function."""

import pandas as pd
import pytest

from mulegraph.queue import alerted_before, queue_at

DAY1 = pd.Timestamp("2026-06-01")
DAY2 = pd.Timestamp("2026-06-02")


def scores(rows: list[tuple[str, str, float]]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "account_id": [r[0] for r in rows],
            "checkpoint_ts": pd.to_datetime([r[1] for r in rows]),
            "score": [r[2] for r in rows],
        }
    )


def test_queue_rule():
    s = scores(
        [
            ("A000001", "2026-06-01 01:00", 0.9),
            ("A000001", "2026-06-01 02:00", 0.1),  # its best so far today still counts
            ("A000002", "2026-06-01 02:00", 0.5),
            ("A000003", "2026-06-01 02:00", 0.7),
            ("A000004", "2026-06-01 03:00", 0.99),  # after the checkpoint
            ("A000005", "2026-05-31 23:00", 0.95),  # yesterday
        ]
    )
    q = queue_at(DAY1 + pd.Timedelta(hours=2), s, already_alerted=set(), closed=set(), budget=2)
    assert q.index.tolist() == ["A000001", "A000003"]
    assert q.tolist() == [0.9, 0.7]


def test_alerted_and_closed_accounts_give_their_slot_away():
    s = scores([(f"A00000{i}", "2026-06-01 05:00", 1 - i / 10) for i in range(1, 5)])
    q = queue_at(DAY1 + pd.Timedelta(hours=5), s, {"A000001"}, {"A000002"}, budget=2)
    assert q.index.tolist() == ["A000003", "A000004"]


def test_midnight_checkpoint_closes_the_previous_day():
    s = scores([("A000001", "2026-06-01 23:00", 0.8), ("A000002", "2026-06-02 00:00", 0.6)])
    q = queue_at(DAY2, s, set(), set())
    assert q.index.tolist() == ["A000001", "A000002"]


def test_a_new_day_starts_empty():
    s = scores([("A000001", "2026-06-01 23:00", 0.8), ("A000002", "2026-06-02 01:00", 0.6)])
    q = queue_at(DAY2 + pd.Timedelta(hours=1), s, set(), set())
    assert q.index.tolist() == ["A000002"]


def test_ties_are_broken_by_account_id():
    s = scores([("A000009", "2026-06-01 04:00", 0.5), ("A000002", "2026-06-01 04:00", 0.5)])
    q = queue_at(DAY1 + pd.Timedelta(hours=4), s, set(), set(), budget=1)
    assert q.index.tolist() == ["A000002"]


def test_no_scores_today_gives_an_empty_queue():
    q = queue_at(DAY1 + pd.Timedelta(hours=1), scores([]), set(), set())
    assert q.empty
    assert q.name == "score"


def test_scores_need_the_contract_columns():
    with pytest.raises(KeyError, match="checkpoint_ts"):
        queue_at(DAY1, pd.DataFrame({"account_id": [], "ts": [], "score": []}), set(), set())


def test_alerted_before_collects_earlier_final_queues():
    s = scores(
        [
            ("A000001", "2026-06-01 10:00", 0.9),
            ("A000002", "2026-06-01 10:00", 0.8),
            ("A000003", "2026-06-02 00:00", 0.7),  # midnight: still day 1's queue
            ("A000001", "2026-06-02 10:00", 0.9),
            ("A000004", "2026-06-02 10:00", 0.1),
        ]
    )
    # Day 1's final queue at budget 2 holds A000001 and A000002, so day 2 skips them.
    assert alerted_before(DAY2 + pd.Timedelta(hours=10), s, closed=set(), budget=2) == {
        "A000001",
        "A000002",
    }
    q = queue_at(
        DAY2 + pd.Timedelta(hours=10),
        s,
        alerted_before(DAY2 + pd.Timedelta(hours=10), s, closed=set(), budget=2),
        set(),
        budget=2,
    )
    assert q.index.tolist() == ["A000004"]
    assert alerted_before(DAY1 + pd.Timedelta(hours=10), s, closed=set(), budget=2) == set()
