"""CLI entry point: python -m mulegraph.sim run --level 3 --seed 42 [--toy]."""

from __future__ import annotations

import argparse
from pathlib import Path

from mulegraph.sim.config import SimConfig
from mulegraph.sim.world import World


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mulegraph.sim", description="Run the payment simulator")
    sub = parser.add_subparsers(dest="cmd", required=True)
    run_p = sub.add_parser("run", help="Generate a simulated dataset")
    run_p.add_argument("--level", type=int, default=3)
    run_p.add_argument("--seed", type=int, default=42)
    run_p.add_argument("--toy", action="store_true")
    run_p.add_argument("--out", type=Path, default=None)

    args = parser.parse_args(argv)
    cfg = SimConfig.for_level(args.level, seed=args.seed, toy=args.toy)
    out_dir = args.out or cfg.default_out_dir()
    result = World(cfg).run()
    result.write(out_dir)
    print(
        f"Wrote {out_dir}: {len(result.accounts)} accounts, "
        f"{len(result.payments)} payments (seed={cfg.seed})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
