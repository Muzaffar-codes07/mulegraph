"""Ground truth: who the mules are and where every scam rupee went.

Only mulegraph/eval/ and the API's results router may read this. The simulator may
write it. tests/test_no_truth_leak.py fails the build if anything else touches it.
"""

from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import pyarrow as pa

from mulegraph.io import ACCOUNT_ID, TS, TableSpec, col, read_table, write_table

ROLES = ("normal", "lookalike", "victim", "mule_l1", "mule_l2", "cashout", "gang")

RING_ID = r"^R\d{3,}$"
SCAM_CASE_ID = r"^S\d{4,}$"

ACCOUNTS_TRUTH = TableSpec(
    "accounts_truth",
    pa.schema(
        [
            col("account_id", pa.string()),
            col("role", pa.string()),
            col("ring_id", pa.string(), optional=True),
            col("recruited_at", TS, optional=True),
            col("first_scam_in_at", TS, optional=True),
        ]
    ),
    key=("account_id",),
    allowed={"role": ROLES},
    patterns={"account_id": ACCOUNT_ID, "ring_id": RING_ID},
)

PAYMENTS_TRUTH = TableSpec(
    "payments_truth",
    pa.schema([col("txn_id", pa.int64()), col("scam_case_id", pa.string(), optional=True)]),
    key=("txn_id",),
    patterns={"scam_case_id": SCAM_CASE_ID},
)

TAINT_LEDGER = TableSpec(
    "taint_ledger",
    pa.schema(
        [
            col("scam_case_id", pa.string()),
            col("account_id", pa.string()),
            col("txn_id", pa.int64()),
            col("ts", TS),
            col("amount_in_paise", pa.int64()),
            col("amount_out_paise", pa.int64()),
            col("held_after_paise", pa.int64()),
        ]
    ),
    patterns={"scam_case_id": SCAM_CASE_ID, "account_id": ACCOUNT_ID},
    zero_or_more=("amount_in_paise", "amount_out_paise", "held_after_paise"),
)


@dataclass(frozen=True)
class Truth:
    accounts: pd.DataFrame
    payments: pd.DataFrame
    ledger: pd.DataFrame


def write_truth(truth: Truth, folder: Path) -> None:
    write_table(truth.accounts, folder, ACCOUNTS_TRUTH)
    write_table(truth.payments, folder, PAYMENTS_TRUTH)
    write_table(truth.ledger, folder, TAINT_LEDGER)


def load_truth(folder: Path) -> Truth:
    return Truth(
        accounts=read_table(folder, ACCOUNTS_TRUTH),
        payments=read_table(folder, PAYMENTS_TRUTH),
        ledger=read_table(folder, TAINT_LEDGER),
    )
