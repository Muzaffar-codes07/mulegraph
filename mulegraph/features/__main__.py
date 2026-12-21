"""Build features.parquet: python -m mulegraph.features build --data data/sim/level3_seed42"""

import argparse
import time
from pathlib import Path

import pandas as pd

from mulegraph import io
from mulegraph.features import account_features


def build(data: Path, every_hours: int = 1) -> Path:
    """Write every account's features at each checkpoint of the dataset to features.parquet."""
    ds = io.read_dataset(data)
    start, end = pd.Timestamp(ds.meta.start_ts), pd.Timestamp(ds.meta.end_ts)
    checkpoints = pd.date_range(
        start + pd.Timedelta(hours=every_hours), end, freq=f"{every_hours}h"
    )
    frames = []
    began = time.perf_counter()
    for i, c in enumerate(checkpoints, 1):
        f = account_features(ds.payments, ds.accounts, c)
        frames.append(f.reset_index().assign(checkpoint_ts=c))
        if i % 24 == 0 or i == len(checkpoints):
            print(f"  {i}/{len(checkpoints)} checkpoints, {time.perf_counter() - began:.0f}s")
    table = pd.concat(frames, ignore_index=True)
    table = table[["checkpoint_ts", "account_id", *io.FEATURE_COLUMNS]]
    table["checkpoint_ts"] = table["checkpoint_ts"].astype("datetime64[us]")
    return io.write_table(table, data, io.FEATURES)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mulegraph.features")
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build", help="write features.parquet into a dataset folder")
    b.add_argument(
        "--data", type=Path, required=True, help="a dataset folder, e.g. data/sim/toy_seed42"
    )
    b.add_argument("--every", type=int, default=1, help="hours between checkpoints (default 1)")
    args = parser.parse_args(argv)
    path = build(args.data, args.every)
    print(f"Wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
