"""CLI entrypoint: python -m mulegraph.sim run --level 3 --seed 42 [--toy]."""

from __future__ import annotations

import argparse
from pathlib import Path

from mulegraph.sim.config import SimConfig
from mulegraph.sim.world import World


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="mulegraph.sim", description="Run the MuleGraph payment simulator"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="Simulate a dataset and write Parquet files")
    run_p.add_argument("--level", type=int, default=3, choices=[1, 2, 3, 4, 5])
    run_p.add_argument("--seed", type=int, default=42)
    run_p.add_argument(
        "--toy", action="store_true", help="Generate the 200-account, 1-gang toy dataset"
    )
    run_p.add_argument("--config", type=Path, default=None, help="Optional YAML config file")
    run_p.add_argument("--out", type=Path, default=None, help="Output folder override")

    args = parser.parse_args(argv)

    if args.command == "run":
        if args.config is not None:
            cfg = SimConfig.from_yaml(args.config)
        elif args.toy:
            cfg = SimConfig.for_toy(seed=args.seed, level=args.level)
        else:
            cfg = SimConfig.for_level(level=args.level, seed=args.seed)

        out_dir = args.out or cfg.default_out_dir()
        output = World(cfg).run()
        output.write(out_dir)
        print(
            f"Wrote {out_dir}: "
            f"{output.meta.n_accounts} accounts, "
            f"{output.meta.n_payments} payments, "
            f"{len(output.complaints)} complaints, "
            f"{output.meta.n_rings} rings"
        )
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
