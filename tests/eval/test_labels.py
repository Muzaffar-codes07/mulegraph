import pandas as pd
import pytest

from mulegraph.eval.labels import labels_at

RECRUITED = pd.Timestamp("2026-06-10 09:00")
FIRST_SCAM = pd.Timestamp("2026-06-12 15:30")
LATER = pd.Timestamp("2026-06-20")
MOMENT = pd.Timedelta(microseconds=1)

# One account for each role, plus a mule that never received any scam money.
TRUTH = pd.DataFrame(
    [
        ("A000001", "normal", pd.NaT, pd.NaT),
        ("A000002", "lookalike", pd.NaT, pd.NaT),
        ("A000003", "victim", pd.NaT, pd.NaT),
        ("A000004", "gang", pd.NaT, FIRST_SCAM),
        ("A000005", "mule_l1", RECRUITED, FIRST_SCAM),
        ("A000006", "mule_l2", RECRUITED, FIRST_SCAM),
        ("A000007", "cashout", RECRUITED, FIRST_SCAM),
        ("A000008", "mule_l1", RECRUITED, pd.NaT),
        ("CASH_A", "normal", pd.NaT, pd.NaT),
    ],
    columns=["account_id", "role", "recruited_at", "first_scam_in_at"],
)
EVERYONE = pd.Index(TRUTH["account_id"])
MULES = ["A000005", "A000006", "A000007"]


@pytest.mark.parametrize(
    ("checkpoint", "label"),
    [
        (RECRUITED - MOMENT, None),
        (RECRUITED, None),
        (FIRST_SCAM - MOMENT, None),
        (FIRST_SCAM, 1),
        (LATER, 1),
    ],
)
def test_label_timing(checkpoint, label):
    """A mule is left out until its first scam money arrives, and is positive from then on."""
    labels = labels_at(TRUTH, EVERYONE, checkpoint)
    assert [labels.get(account) for account in MULES] == [label] * 3


@pytest.mark.parametrize("checkpoint", [RECRUITED - MOMENT, LATER])
def test_everyone_else_is_always_0(checkpoint):
    labels = labels_at(TRUTH, EVERYONE, checkpoint)
    others = ["A000001", "A000002", "A000003", "A000004", "CASH_A"]
    assert labels[others].tolist() == [0] * 5


def test_a_mule_that_never_received_scam_money_is_left_out():
    assert "A000008" not in labels_at(TRUTH, EVERYONE, LATER)


def test_labels_cover_only_the_accounts_asked_for_in_their_order():
    labels = labels_at(TRUTH, pd.Index(["A000006", "A000001"]), LATER)
    assert labels.to_dict() == {"A000006": 1, "A000001": 0}
    assert labels.index.tolist() == ["A000006", "A000001"]


def test_an_account_missing_from_the_truth_is_an_error():
    with pytest.raises(KeyError, match="A999999"):
        labels_at(TRUTH, pd.Index(["A000001", "A999999"]), LATER)
