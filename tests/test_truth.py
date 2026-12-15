import pandas as pd
import pytest

from mulegraph import truth
from mulegraph.io import SchemaError

TS = pd.Timestamp("2026-06-03T10:00:00")


def sample() -> truth.Truth:
    return truth.Truth(
        accounts=pd.DataFrame(
            {
                "account_id": ["A000001", "A000002"],
                "role": ["normal", "mule_l1"],
                "ring_id": [None, "R001"],
                "recruited_at": [pd.NaT, TS],
                "first_scam_in_at": [pd.NaT, TS],
            }
        ),
        payments=pd.DataFrame({"txn_id": [1, 2], "scam_case_id": [None, "S0001"]}),
        ledger=pd.DataFrame(
            {
                "scam_case_id": ["S0001"],
                "account_id": ["A000002"],
                "txn_id": [2],
                "ts": [TS],
                "amount_in_paise": [45_000],
                "amount_out_paise": [0],
                "held_after_paise": [45_000],
            }
        ),
    )


def test_truth_round_trip(tmp_path):
    truth.write_truth(sample(), tmp_path)
    back = truth.load_truth(tmp_path)
    assert back.accounts["role"].tolist() == ["normal", "mule_l1"]
    assert back.accounts["ring_id"].isna().tolist() == [True, False]
    assert back.accounts["recruited_at"].isna().tolist() == [True, False]
    assert back.payments["scam_case_id"].isna().tolist() == [True, False]
    assert back.ledger["held_after_paise"].tolist() == [45_000]


def test_unknown_role_is_rejected(tmp_path):
    bad = sample()
    bad.accounts["role"] = ["normal", "boss"]
    with pytest.raises(SchemaError, match="role.*boss"):
        truth.write_truth(bad, tmp_path)


def test_negative_held_amount_is_rejected(tmp_path):
    bad = sample()
    bad.ledger["held_after_paise"] = [-1]
    with pytest.raises(SchemaError, match="held_after_paise"):
        truth.write_truth(bad, tmp_path)
