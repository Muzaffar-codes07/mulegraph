"""python -m mulegraph.eval.tune_baselines --seeds 42 43 44 --tries 20

Tunes the rules baseline and the per-account XGBoost on the validation days (25-30) only (#46).
Use --only rules (or --only per_account) to tune just one baseline.
Each try is scored by its PR-AUC over the 6-hourly validation checkpoints, averaged over the
seeds. The test days are never loaded. Every try is one MLflow run in the "mulegraph-tuning"
experiment. The best settings are printed; copy them into mulegraph/models/rules.py and
configs/model.yaml.
"""

import argparse
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd
import yaml
from sklearn.metrics import average_precision_score

from mulegraph.eval.data import LabelledData
from mulegraph.models import boosting, rules
from mulegraph.models.base import Checkpoint
from mulegraph.models.boosting import fit_xgboost
from mulegraph.models.rules import RulesScorer

# Rule setting name -> the constant in mulegraph/models/rules.py.
RULE_CONSTANTS = {
    "pass_through_min": "PASS_THROUGH_MIN",
    "dwell_max_min": "DWELL_MAX_MIN",
    "new_senders_min": "NEW_SENDERS_MIN",
    "dormant_days_min": "DORMANT_DAYS_MIN",
    "big_in_rupees": "BIG_IN_RUPEES",
    "fan_out_min": "FAN_OUT_MIN",
    "round_share_min": "ROUND_SHARE_MIN",
}


class Prepared:
    """What the tries need from one seed, prepared once: no graphs, no test days."""

    def __init__(self, folder: Path, need_train: bool = True):
        data = LabelledData(folder)
        self.seed = data.meta.seed
        if need_train:
            train = data.training("train")
            self.train_x, self.train_y = _stack(train)
            del train
        else:
            self.train_x = pd.DataFrame()
            self.train_y = pd.Series(dtype=int)
        self.val = [(cp.features, cp.labels) for cp in data.training("validation")]
        self.val_x, self.val_y = _stack_pairs(self.val)


def _stack(checkpoints: list[Checkpoint]) -> tuple[pd.DataFrame, pd.Series]:
    return _stack_pairs([(cp.features, cp.labels) for cp in checkpoints])


def _stack_pairs(pairs: list[tuple[pd.DataFrame, pd.Series]]) -> tuple[pd.DataFrame, pd.Series]:
    x = pd.concat([features.loc[labels.index] for features, labels in pairs])
    return x, pd.concat([labels for _, labels in pairs])


def rule_defaults() -> dict[str, float]:
    return {name: getattr(rules, constant) for name, constant in RULE_CONSTANTS.items()}


def sample_rules(rng: np.random.Generator) -> dict[str, float]:
    # float("inf") turns R2 or R4 off so the search can drop rules that only add false alarms.
    new_senders = rng.choice([2, 3, 4, 5, 6, 7, 8, 9, 10, float("inf")])
    fan_out = rng.choice([2, 3, 4, 5, 6, 7, 8, 9, 10, 12, float("inf")])
    return {
        "pass_through_min": round(float(rng.uniform(0.5, 0.95)), 2),
        "dwell_max_min": int(rng.choice([15, 30, 60, 120, 240, 720, 1440, 2880])),
        "new_senders_min": float("inf") if np.isinf(new_senders) else int(new_senders),
        "dormant_days_min": int(rng.integers(5, 31)),
        "big_in_rupees": int(
            rng.choice([1_000, 2_000, 5_000, 10_000, 20_000, 30_000, 50_000, 75_000, 100_000])
        ),
        "fan_out_min": float("inf") if np.isinf(fan_out) else int(fan_out),
        "round_share_min": round(float(rng.uniform(0.2, 0.9)), 2),
    }


def xgboost_defaults() -> dict:
    return yaml.safe_load(boosting.CONFIG.read_text(encoding="utf-8"))["xgboost"]


def sample_xgboost(rng: np.random.Generator) -> dict:
    return {
        "n_estimators": int(rng.choice([100, 200, 400, 600, 800])),
        "max_depth": int(rng.integers(3, 10)),
        "learning_rate": round(float(np.exp(rng.uniform(np.log(0.02), np.log(0.2)))), 4),
        "subsample": round(float(rng.uniform(0.6, 1.0)), 2),
        "colsample_bytree": round(float(rng.uniform(0.5, 1.0)), 2),
        "min_child_weight": int(rng.choice([1, 3, 5, 10, 20])),
        "eval_metric": "aucpr",
    }


@contextmanager
def rule_settings(settings: dict[str, float]) -> Iterator[None]:
    """Set the constants of rules.py for one try, then put the old values back."""
    old = rule_defaults()
    try:
        for name, value in settings.items():
            setattr(rules, RULE_CONSTANTS[name], value)
        yield
    finally:
        for name, value in old.items():
            setattr(rules, RULE_CONSTANTS[name], value)


@contextmanager
def xgboost_settings(settings: dict) -> Iterator[None]:
    """Point fit_xgboost at a temporary config with these settings for one try."""
    old = boosting.CONFIG
    config = yaml.safe_load(old.read_text(encoding="utf-8"))
    config["xgboost"] = settings
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "model.yaml"
        path.write_text(yaml.safe_dump(config), encoding="utf-8")
        boosting.CONFIG = path
        try:
            yield
        finally:
            boosting.CONFIG = old


def score_rules(prepared: Prepared) -> float:
    scorer = RulesScorer()
    scores, labels = [], []
    for features, y in prepared.val:
        cp = Checkpoint(pd.Timestamp(0), features, None)  # type: ignore[arg-type]
        scores.append(scorer.score(cp).loc[y.index])
        labels.append(y)
    return float(average_precision_score(pd.concat(labels), pd.concat(scores)))


def score_xgboost(prepared: Prepared) -> float:
    model = fit_xgboost(prepared.train_x, prepared.train_y, prepared.val_x, prepared.val_y)
    proba = model.predict_proba(prepared.val_x)[:, 1]
    return float(average_precision_score(prepared.val_y, proba))


def tune(prepared: list[Prepared], tries: int, rng_seed: int, only: str | None = None) -> None:
    mlflow.set_experiment("mulegraph-tuning")
    seeds = [p.seed for p in prepared]
    kinds = {
        "rules": (rule_defaults(), sample_rules, rule_settings, score_rules),
        "per_account": (xgboost_defaults(), sample_xgboost, xgboost_settings, score_xgboost),
    }
    if only is not None:
        kinds = {only: kinds[only]}
    for kind, (defaults, sample, apply, score) in kinds.items():
        rng = np.random.default_rng(rng_seed)
        candidates = [("default", defaults)] + [
            (f"try {i}", sample(rng)) for i in range(1, tries + 1)
        ]
        results = []
        for label, settings in candidates:
            with mlflow.start_run(run_name=f"{kind} {label}"):
                mlflow.set_tags({"model": kind, "try": label, "part": "validation"})
                mlflow.log_params({f"setting.{k}": v for k, v in settings.items()})
                with apply(settings):
                    per_seed = {p.seed: score(p) for p in prepared}
                for seed, value in per_seed.items():
                    mlflow.log_metric(f"validation_pr_auc_seed{seed}", value)
                mean = float(np.mean(list(per_seed.values())))
                mlflow.log_metric("validation_pr_auc_mean", mean)
            results.append((mean, label, settings))
            print(f"{kind} {label}: mean PR-AUC {mean:.4f} (seeds {seeds})", flush=True)
        _report(kind, results, tries)


def _report(kind: str, results: list[tuple[float, str, dict]], tries: int) -> None:
    default = results[0]
    best = max(results, key=lambda r: r[0])
    print(f"\n{kind}: {tries} tries. Default {default[0]:.4f}. Best {best[1]} {best[0]:.4f}:")
    print(yaml.safe_dump(best[2], sort_keys=False))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m mulegraph.eval.tune_baselines")
    parser.add_argument("--level", type=int, default=3)
    parser.add_argument("--seeds", type=int, nargs="+", default=[42, 43, 44])
    parser.add_argument("--tries", type=int, default=20)
    parser.add_argument("--rng", type=int, default=0, help="seed of the random search")
    parser.add_argument(
        "--only",
        choices=["rules", "per_account"],
        default=None,
        help="tune only one baseline",
    )
    args = parser.parse_args(argv)
    need_train = args.only != "rules"
    prepared = []
    for seed in args.seeds:
        print(f"preparing level {args.level} seed {seed}", flush=True)
        prepared.append(
            Prepared(Path(f"data/sim/level{args.level}_seed{seed}"), need_train=need_train)
        )
    tune(prepared, args.tries, args.rng, only=args.only)


if __name__ == "__main__":
    main()
