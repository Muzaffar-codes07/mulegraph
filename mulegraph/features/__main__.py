"""python -m mulegraph.features build --data data/sim/level3_seed42"""

import argparse
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from mulegraph import io
from mulegraph.features import account_features


def build(folder: Path) -> Path:
    """Write features.parquet: every active account at every hour of the dataset."""
    data = io.read_dataset(folder)
    hour = pd.Timedelta(hours=1)
    hours = pd.date_range(pd.Timestamp(data.meta.start_ts) + hour, data.meta.end_ts, freq=hour)
    # Looking up a category is much faster than looking up a million account IDs as text.
    payments = data.payments.astype({"src_account": "category", "dst_account": "category"})

    # A full dataset is about 20 million rows, so write each hour instead of holding them all.
    path = folder / io.FEATURES.filename
    unfinished = path.with_suffix(".tmp")
    schema = io.FEATURES.schema
    with pq.ParquetWriter(unfinished, schema) as file:
        for c in hours:
            rows = account_features(payments, data.accounts, c).reset_index()
            file.write_table(pa.Table.from_pandas(rows.assign(checkpoint_ts=c), schema=schema))
    return unfinished.replace(path)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m mulegraph.features")
    commands = parser.add_subparsers(required=True)
    command = commands.add_parser("build", help="write features.parquet into a dataset folder")
    command.add_argument("--data", type=Path, required=True, help="the dataset folder")
    print(f"Wrote {build(parser.parse_args(argv).data)}")


if __name__ == "__main__":
    main()
