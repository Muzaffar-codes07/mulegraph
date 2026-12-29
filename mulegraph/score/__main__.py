"""python -m mulegraph.score --level 3 --seed 42

Scores the test days with MuleGraph and both baselines. Writes scores.parquet, and
explanations.parquet with the reasons for the alerts, beside the dataset. Train the models first,
with python -m mulegraph.models train.
"""

import argparse
from pathlib import Path

import mlflow

from mulegraph.io import Meta
from mulegraph.models.base import BaseScorer
from mulegraph.models.hybrid import MuleGraphScorer
from mulegraph.models.per_account import PerAccountScorer
from mulegraph.models.rules import RulesScorer
from mulegraph.score.hourly import write_scores


def score(folder: Path, run_id: str | None = None) -> None:
    run_id = run_id or _newest_run(folder)
    scorers = load_scorers(run_id)
    print(f"Scoring {folder} with run {run_id}: {', '.join(s.name for s in scorers)}")
    print(f"Wrote {write_scores(folder, scorers, run_id)}")


def load_scorers(run_id: str) -> list[BaseScorer]:
    """All three methods. MuleGraph and the per-account baseline come from the same run."""
    files = Path(mlflow.artifacts.download_artifacts(run_id=run_id, artifact_path="model"))
    if not (files / "per_account.json").exists():
        raise SystemExit(
            f"Run {run_id} has no per-account baseline, "
            "because it was trained before the baseline was added.\n"
            "Train again: python -m mulegraph.models train"
        )
    return [MuleGraphScorer.load(files), PerAccountScorer.load(files), RulesScorer()]


def _newest_run(folder: Path) -> str:
    """The last run that finished and was trained on exactly this dataset."""
    meta = Meta.read(folder)
    trained_on = {
        "level": meta.level,
        "seed": meta.seed,
        "data_commit": meta.git_commit,
        "n_payments": meta.n_payments,
    }
    runs = mlflow.search_runs(
        experiment_names=["mulegraph"],
        filter_string=" and ".join(
            ["status = 'FINISHED'"] + [f"params.{k} = '{v}'" for k, v in trained_on.items()]
        ),
        order_by=["start_time DESC"],
        max_results=1,
        output_format="list",
    )
    if not runs:
        raise SystemExit(
            f"No finished run was trained on {folder}. "
            f"First run: python -m mulegraph.models train --data {folder.as_posix()}\n"
            "Or choose a run yourself with --run."
        )
    return runs[0].info.run_id


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m mulegraph.score")
    parser.add_argument("--level", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--data", type=Path, help="another dataset folder, such as the toy one")
    parser.add_argument("--run", help="an MLflow run ID, to use another model than the newest")
    args = parser.parse_args(argv)
    score(args.data or Path(f"data/sim/level{args.level}_seed{args.seed}"), args.run)


if __name__ == "__main__":
    main()
