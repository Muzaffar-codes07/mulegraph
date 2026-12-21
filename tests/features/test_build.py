import pandas as pd

from mulegraph import io
from mulegraph.features.__main__ import main

from .test_features import MULE_DAY, accounts


def test_build_writes_features_parquet(tmp_path):
    io.write_table(accounts(), tmp_path, io.ACCOUNTS)
    io.write_table(MULE_DAY, tmp_path, io.PAYMENTS)
    io.write_table(
        pd.DataFrame(
            {
                "complaint_id": pd.Series(dtype="str"),
                "victim_account": pd.Series(dtype="str"),
                "txn_id": pd.Series(dtype="int64"),
                "amount_paise": pd.Series(dtype="int64"),
                "reported_at": pd.Series(dtype="datetime64[us]"),
            }
        ),
        tmp_path,
        io.COMPLAINTS,
    )
    io.Meta(3, 42, "2026-06-19T00:00:00", "2026-06-21T00:00:00", 6, 6, 0, "test").write(tmp_path)

    assert main(["build", "--data", str(tmp_path), "--every", "6"]) == 0

    f = io.read_table(tmp_path, io.FEATURES)
    assert f["checkpoint_ts"].nunique() == 8  # 06:00, 12:00, 18:00, 00:00 on two days
    assert f["checkpoint_ts"].max() == pd.Timestamp("2026-06-21")
