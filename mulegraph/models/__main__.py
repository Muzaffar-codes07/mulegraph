"""python -m mulegraph.models train --level 3 --seed 42

Trains MuleGraph on one dataset and logs the run in MLflow. To see the runs: mlflow ui
"""

import argparse
import subprocess
import tempfile
from pathlib import Path

import mlflow
import pandas as pd
import yaml

from mulegraph.eval.data import LabelledData
from mulegraph.models.boosting import CONFIG
from mulegraph.models.hybrid import MuleGraphScorer

TOO_GOOD = 0.98


def train(folder: Path, test: bool = False) -> None:
    data = LabelledData(folder)
    meta = data.meta
    mlflow.set_experiment("mulegraph")
    with mlflow.start_run(run_name=f"mulegraph level {meta.level} seed {meta.seed}"):
        mlflow.set_tag("git_commit", _git_commit())
        mlflow.log_params(
            {
                "level": meta.level,
                "seed": meta.seed,
                "data": folder.as_posix(),
                "data_commit": meta.git_commit,
                "n_accounts": meta.n_accounts,
                "n_payments": meta.n_payments,
                "n_rings": meta.n_rings,
            }
        )
        settings = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
        mlflow.log_params(pd.json_normalize(settings).iloc[0].to_dict())

        scorer = MuleGraphScorer()
        scorer.fit(data.training("train"), data.training("validation"))
        for epoch, pr_auc in enumerate(scorer.network_history):
            mlflow.log_metric("network_pr_auc", pr_auc, step=epoch)
        with tempfile.TemporaryDirectory() as model:
            scorer.save(Path(model))
            mlflow.log_artifacts(model, "model")

        for part in ["validation", "test"] if test else ["validation"]:
            found = data.evaluate(scorer, part)
            mlflow.log_metrics({f"{part}_{name}": value for name, value in found.items()})
            print(
                f"{part}: PR-AUC {found['pr_auc']:.3f} (random scores: {found['mule_share']:.3f}), "
                f"{found['caught_24h']:.0%} of mules caught within 24 hours"
            )
            if found["pr_auc"] > TOO_GOOD:
                print(
                    f"PR-AUC is above {TOO_GOOD}: the data may be too easy. "
                    "Tell Saharsha before you tune anything (#40)."
                )


def _git_commit() -> str:
    """The commit of this code, ending in -dirty if a file was changed since."""
    command = ["git", "describe", "--always", "--dirty", "--exclude=*"]
    try:
        here = Path(__file__).parent
        return subprocess.check_output(command, cwd=here, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m mulegraph.models")
    commands = parser.add_subparsers(required=True)
    command = commands.add_parser("train", help="train MuleGraph and log the run in MLflow")
    command.add_argument("--level", type=int, default=3)
    command.add_argument("--seed", type=int, default=42)
    command.add_argument("--data", type=Path, help="another dataset folder, such as the toy one")
    command.add_argument(
        "--test", action="store_true", help="also score the test days: only for reported numbers"
    )
    args = parser.parse_args(argv)
    train(args.data or Path(f"data/sim/level{args.level}_seed{args.seed}"), args.test)


if __name__ == "__main__":
    main()
