"""The data contracts in mulegraph/io.py. A change here needs all three approvals."""

import json

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from mulegraph import io

TS = pd.Timestamp("2026-06-01T09:30:00")


def accounts() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "account_id": ["A000001", "A000002", "CASH_A"],
            "bank_id": ["A", "B", "A"],
            "persona": ["student", "merchant", "cash_sink"],
            "opened_at": [TS, TS, TS],
            "initial_balance_paise": [500_000, 0, 0],
        }
    )


def payments() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "txn_id": [1, 2],
            "ts": [TS, TS + pd.Timedelta(hours=1)],
            "src_account": ["A000001", "A000002"],
            "dst_account": ["A000002", "CASH_A"],
            "amount_paise": [45_000, 45_000],
            "channel": ["P2P", "ATM_CASHOUT"],
            "src_bank": ["A", "B"],
            "dst_bank": ["B", "A"],
        }
    )


def complaints() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "complaint_id": ["C0001"],
            "victim_account": ["A000001"],
            "txn_id": [1],
            "amount_paise": [45_000],
            "reported_at": [TS + pd.Timedelta(hours=5)],
        }
    )


def meta() -> io.Meta:
    return io.Meta(
        level=3,
        seed=42,
        start_ts="2026-06-01T00:00:00",
        end_ts="2026-07-16T00:00:00",
        n_accounts=3,
        n_payments=2,
        n_rings=1,
        git_commit="abc1234",
    )


def write_dataset(path):
    io.write_table(accounts(), path, io.ACCOUNTS)
    io.write_table(payments(), path, io.PAYMENTS)
    io.write_table(complaints(), path, io.COMPLAINTS)
    meta().write(path)


def test_dataset_round_trip(tmp_path):
    write_dataset(tmp_path)

    ds = io.read_dataset(tmp_path)

    assert ds.meta == meta()
    assert ds.accounts["account_id"].tolist() == ["A000001", "A000002", "CASH_A"]
    assert ds.payments["amount_paise"].dtype == "int64"
    assert ds.payments["ts"].tolist() == payments()["ts"].tolist()
    assert ds.complaints["txn_id"].tolist() == [1]


def test_read_dataset_never_returns_truth(tmp_path):
    write_dataset(tmp_path)
    assert set(vars(io.read_dataset(tmp_path))) == {"accounts", "payments", "complaints", "meta"}


def test_column_order_does_not_matter_on_write(tmp_path):
    shuffled = payments()[list(reversed(payments().columns))]
    io.write_table(shuffled, tmp_path, io.PAYMENTS)
    assert pq.read_schema(tmp_path / "payments.parquet").names == io.PAYMENTS.schema.names


@pytest.mark.parametrize("make", [accounts, payments, complaints])
def test_empty_tables_are_valid(tmp_path, make):
    spec = {"accounts": io.ACCOUNTS, "payments": io.PAYMENTS, "complaints": io.COMPLAINTS}[
        make.__name__
    ]
    io.write_table(make().iloc[:0], tmp_path, spec)
    assert len(io.read_table(tmp_path, spec)) == 0


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda df: df.drop(columns="channel"), "missing.*channel"),
        (lambda df: df.assign(role="mule_l1"), "unexpected.*role"),
        (lambda df: df.assign(amount_paise=[450.0, 450.5]), "amount_paise.*integer"),
        (lambda df: df.assign(amount_paise=[0, 45_000]), "amount_paise.*above 0"),
        (lambda df: df.assign(channel=["P2P", "UPI"]), "channel.*UPI"),
        (lambda df: df.assign(src_bank=["A", "Z"]), "src_bank.*Z"),
        (lambda df: df.assign(src_account=["A1", "A000002"]), "src_account.*A1"),
        (lambda df: df.assign(src_account=[None, "A000002"]), "src_account.*empty"),
        (lambda df: df.assign(txn_id=[1, 1]), "duplicate.*txn_id"),
        (lambda df: df.assign(ts=df["ts"].dt.tz_localize("Asia/Kolkata")), "ts.*timezone"),
    ],
)
def test_bad_payments_are_rejected(tmp_path, change, message):
    with pytest.raises(io.SchemaError, match=message):
        io.write_table(change(payments()), tmp_path, io.PAYMENTS)
    assert not (tmp_path / "payments.parquet").exists()


def test_negative_opening_balance_is_rejected(tmp_path):
    bad = accounts().assign(initial_balance_paise=[-1, 0, 0])
    with pytest.raises(io.SchemaError, match="initial_balance_paise.*0 or more"):
        io.write_table(bad, tmp_path, io.ACCOUNTS)


def test_reading_a_file_with_the_wrong_types_fails(tmp_path):
    wrong = pa.Table.from_pandas(payments().assign(amount_paise=[450.0, 450.0]))
    pq.write_table(wrong, tmp_path / "payments.parquet")
    with pytest.raises(io.SchemaError, match="amount_paise"):
        io.read_table(tmp_path, io.PAYMENTS)


def test_a_file_saved_by_plain_pandas_can_be_read(tmp_path):
    payments().astype({"ts": "datetime64[us]"}).to_parquet(tmp_path / "payments.parquet")
    assert io.read_table(tmp_path, io.PAYMENTS)["src_account"].tolist() == ["A000001", "A000002"]


def test_meta_with_a_missing_field_fails(tmp_path):
    (tmp_path / "meta.json").write_text(json.dumps({"level": 3}), encoding="utf-8")
    with pytest.raises(io.SchemaError, match="meta.json"):
        io.Meta.read(tmp_path)


def test_features_contract(tmp_path):
    assert len(io.FEATURE_COLUMNS) == 18
    row = {"checkpoint_ts": [TS], "account_id": ["A000001"]}
    row |= {name: [0.0] for name in io.FEATURE_COLUMNS}
    row["dwell_median_min"] = [None]  # no money passed through, so there is no dwell time
    io.write_table(pd.DataFrame(row), tmp_path, io.FEATURES)
    assert io.read_table(tmp_path, io.FEATURES)["dwell_median_min"].isna().all()


def test_scores_contract(tmp_path):
    df = pd.DataFrame(
        {
            "model": ["mulegraph", "rules"],
            "checkpoint_ts": [TS, TS],
            "account_id": ["A000001", "A000001"],
            "score": [0.9, 0.2],
        }
    )
    io.write_table(df, tmp_path, io.SCORES)
    assert io.read_table(tmp_path, io.SCORES)["score"].dtype == "float32"

    with pytest.raises(io.SchemaError, match="duplicate"):
        io.write_table(df.assign(model="rules"), tmp_path, io.SCORES)


def test_explanation_factors_must_be_a_list_of_feature_value_shap(tmp_path):
    good = json.dumps([{"feature": "fan_in_7d", "value": 14, "shap": 0.31}])
    df = pd.DataFrame(
        {
            "model": ["mulegraph"],
            "checkpoint_ts": [TS],
            "account_id": ["A000001"],
            "factors": [good],
            "text": ["Received money from 14 different people in 7 days."],
        }
    )
    io.write_table(df, tmp_path, io.EXPLANATIONS)

    for bad in ["not json", "{}", '[{"feature": "fan_in_7d"}]']:
        with pytest.raises(io.SchemaError, match="factors"):
            io.write_table(df.assign(factors=[bad]), tmp_path, io.EXPLANATIONS)
