import json
import shutil
from dataclasses import replace
from pathlib import Path

import mlflow
import pandas as pd
import pytest
import yaml

from mulegraph.days import DAY_1
from mulegraph.eval import e1
from mulegraph.eval.data import LabelledData
from mulegraph.eval.split import split_rings
from mulegraph.features import account_features
from mulegraph.io import MODELS, write_table
from mulegraph.models import __main__ as command
from mulegraph.models.boosting import CONFIG
from mulegraph.models.graphsage import load_settings
from mulegraph.models.hybrid import MuleGraphScorer
from mulegraph.models.per_account import PerAccountScorer
from mulegraph.models.rules import RulesScorer
from mulegraph.score.hourly import write_scores
from mulegraph.truth import ACCOUNTS_TRUTH

QUICK = replace(load_settings(), max_epochs=3)
CASH_MACHINES = ["CASH_A", "CASH_B"]


@pytest.fixture(scope="module")
def data(dataset) -> LabelledData:
    return LabelledData(dataset)


@pytest.fixture(scope="module")
def truth(dataset) -> pd.DataFrame:
    """The answers, with the part that each mule's ring belongs to."""
    table = pd.read_parquet(dataset / ACCOUNTS_TRUTH.filename)
    part = {ring: part for part, rings in split_rings(table, n_days=12).items() for ring in rings}
    return table.assign(part=table["ring_id"].map(part)).set_index("account_id")


def day(n: int) -> pd.Timestamp:
    """The midnight at the end of a day."""
    return DAY_1 + pd.Timedelta(days=n)


def test_each_part_has_its_own_days(data):
    train, val = data.training("train"), data.training("validation")
    assert (train[0].ts, train[-1].ts, len(train)) == (DAY_1 + pd.Timedelta("6h"), day(6), 24)
    assert (val[0].ts, val[-1].ts, len(val)) == (day(6) + pd.Timedelta("6h"), day(8), 8)


def test_a_model_is_never_trained_on_the_test_days(data):
    with pytest.raises(ValueError, match="test"):
        data.training("test")


@pytest.mark.parametrize(
    ("part", "seen"), [("train", {"train"}), ("validation", {"train", "validation"})]
)
def test_labels_are_true_and_say_nothing_about_other_rings(data, truth, part, seen):
    cp = data.training(part)[-1]
    started = truth[truth["first_scam_in_at"] <= cp.ts]
    assert set(started["part"]) == seen
    assert set(cp.labels.index[cp.labels == 1]) == set(started.index[started["part"] == part])
    no_label = cp.features.index.difference(cp.labels.index)
    assert set(CASH_MACHINES) <= set(no_label)
    assert (truth["role"][no_label.difference(CASH_MACHINES)] == "mule_l1").all()


def test_a_checkpoint_sees_every_account_but_no_labels(data, dataset):
    cp = data.checkpoint(day(5))
    accounts = pd.read_parquet(dataset / "accounts.parquet")
    payments = pd.read_parquet(dataset / "payments.parquet")
    pd.testing.assert_frame_equal(cp.features, account_features(payments, accounts, day(5)))
    assert cp.graph.account_ids == cp.features.index.tolist()
    assert cp.labels is None


class Oracle:
    """Knows the answers, or their opposite."""

    name = "mulegraph"

    def __init__(self, mules: pd.DataFrame, right: bool):
        self.since, self.right = mules["first_scam_in_at"], right
        self.seen: list = []

    def score(self, cp) -> pd.Series:
        assert cp.labels is None
        self.seen.append(cp.ts)
        mule = self.since.reindex(cp.features.index) <= cp.ts
        return (mule == self.right).astype(float)


@pytest.mark.parametrize("part", ["validation", "test"])
def test_perfect_scores_get_perfect_numbers(data, truth, part):
    """The scorer only knows the rings of this part, so the others must not count."""
    oracle = Oracle(truth[truth["part"] == part], right=True)
    found = data.evaluate(oracle, part)
    assert found["pr_auc"] == 1
    assert found["caught_24h"] == 1
    hours = {"validation": (day(6), day(8)), "test": (day(8), day(12))}[part]
    assert oracle.seen == list(pd.date_range(*hours, freq="h")[1:])


def test_a_late_mule_of_an_earlier_ring_does_not_count(dataset, truth, tmp_path):
    """Its ring started in the training days, so the test must not ask who caught it."""
    folder = shutil.copytree(dataset, tmp_path / "copy")
    # Equal scores are queued by account ID, so the last one gets no alert on its first day.
    late = truth.index[truth["part"] == "train"].max()
    table = pd.read_parquet(folder / ACCOUNTS_TRUTH.filename)
    table.loc[table["account_id"] == late, "first_scam_in_at"] = day(8) + pd.Timedelta("1h")
    write_table(table, folder, ACCOUNTS_TRUTH)
    oracle = Oracle(truth[truth["part"] == "test"], right=True)
    found = LabelledData(folder).evaluate(oracle, "test")
    assert found["pr_auc"] == 1
    assert found["caught_24h"] == 1


class Ranked:
    """Scores a mule of one part 1 once it has scam money, and rings of `above` always 2."""

    name = "mulegraph"

    def __init__(self, truth: pd.DataFrame, part: str, above: set[str]):
        self.since = truth["first_scam_in_at"].where(truth["part"] == part)
        self.above = 2.0 * truth["part"].isin(above)

    def score(self, cp) -> pd.Series:
        return (self.above + (self.since <= cp.ts)).reindex(cp.features.index)


@pytest.mark.parametrize(
    ("part", "earlier"), [("validation", {"train"}), ("test", {"train", "validation"})]
)
def test_mules_of_earlier_rings_take_no_places_in_the_queue(data, truth, part, earlier):
    """They score higher, and there are more of them than places."""
    budget = int((truth["part"] == part).sum())
    assert truth["part"].isin(earlier).sum() > budget
    found = data.evaluate(Ranked(truth, part, above=earlier), part, budget)
    assert found["caught_24h"] == 1


def test_accounts_of_later_rings_do_take_places(data, truth):
    """They are ordinary accounts so far, so an alert on one is a wrong alert."""
    scorer = Ranked(truth, "validation", above={"test"})
    places = int((truth["part"] == "test").sum())
    assert data.evaluate(scorer, "validation", budget=places // 2)["caught_24h"] == 0
    assert data.evaluate(scorer, "validation", budget=2 * places)["caught_24h"] == 1


@pytest.mark.parametrize(("part", "budget"), [("validation", 2), ("test", 4)])
def test_cash_machines_do_not_count_and_take_no_places(data, truth, part, budget):
    """They score higher than the mules, and there are just enough places for the mules (#176)."""
    scorer = Ranked(truth, part, above=set())
    scorer.above[CASH_MACHINES] = 2
    found = data.evaluate(scorer, part, budget)
    assert found["pr_auc"] == 1
    assert found["caught_24h"] == 1


class Named(RulesScorer):
    def __init__(self, name: str):
        self.name = name


def test_the_main_experiment_agrees_with_the_training_command(data, dataset, tmp_path):
    """E1 reads the scores from the file. The training command scores the days itself."""
    folder = shutil.copytree(dataset, tmp_path / "copy")
    write_scores(folder, [Named(name) for name in MODELS], run_id="abc")
    places = 10
    found = e1.measure(folder, [places])
    expected = data.evaluate(RulesScorer(), "test", places)
    assert 0 < expected["caught_24h"] < 1  # so that a difference would show
    assert found["caught_24h"].tolist() == [expected["caught_24h"]] * len(MODELS)
    assert found["pr_auc"].tolist() == pytest.approx([expected["pr_auc"]] * len(MODELS), abs=1e-4)


def test_wrong_scores_get_poor_numbers(data, truth):
    found = data.evaluate(Oracle(truth, right=False), "test")
    # PR-AUC can't go far below the share of mules, which is what random scores get.
    assert found["pr_auc"] < 2 * found["mule_share"]


def test_a_saved_model_gives_the_same_scores(data, tmp_path):
    scorer = MuleGraphScorer(QUICK)
    scorer.fit(data.training("train"), data.training("validation"))
    scorer.save(tmp_path)
    loaded = MuleGraphScorer.load(tmp_path)
    assert loaded.settings == QUICK
    cp = data.checkpoint(day(12))
    pd.testing.assert_series_equal(loaded.score(cp), scorer.score(cp), check_exact=True)


@pytest.fixture
def quick_command(tmp_path, monkeypatch):
    """The command with a short training, logging to a folder of its own."""
    monkeypatch.chdir(tmp_path)
    before = mlflow.get_tracking_uri()
    mlflow.set_tracking_uri(f"sqlite:///{(tmp_path / 'mlflow.db').as_posix()}")
    monkeypatch.setattr(command, "MuleGraphScorer", lambda: MuleGraphScorer(QUICK))
    yield command.main
    mlflow.set_tracking_uri(before)


def runs() -> list:
    return mlflow.search_runs(experiment_names=["mulegraph"], output_format="list")


def test_a_run_is_logged_and_repeats(dataset, quick_command, tmp_path):
    for _ in range(2):
        quick_command(["train", "--data", str(dataset)])
    first, second = runs()
    assert first.data.metrics == second.data.metrics
    assert {"validation_pr_auc", "validation_caught_24h"} <= set(first.data.metrics)
    assert not [name for name in first.data.metrics if name.startswith("test_")]
    configured = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))["xgboost"]
    expected = {
        "level": "3",
        "seed": "42",
        "xgboost.max_depth": str(configured["max_depth"]),
        "data_commit": "abc1234",
    }
    assert expected.items() <= first.data.params.items()
    assert first.data.tags["git_commit"]
    files = mlflow.artifacts.download_artifacts(run_id=first.info.run_id, dst_path=str(tmp_path))
    assert MuleGraphScorer.load(Path(files) / "model").settings == QUICK


def test_the_run_also_has_the_per_account_baseline(data, dataset, quick_command):
    """Trained on all training checkpoints, not only on the later ones like MuleGraph's XGBoost."""
    quick_command(["train", "--data", str(dataset)])
    run_id = runs()[0].info.run_id
    files = mlflow.artifacts.download_artifacts(run_id=run_id, artifact_path="model")
    expected = PerAccountScorer()
    expected.fit(data.training("train"), data.training("validation"))
    cp = data.checkpoint(day(12))
    found = PerAccountScorer.load(Path(files)).score(cp)
    pd.testing.assert_series_equal(found, expected.score(cp), check_exact=True)


def test_the_test_days_are_only_scored_when_asked(dataset, quick_command):
    quick_command(["train", "--data", str(dataset), "--test"])
    assert {"test_pr_auc", "test_caught_24h"} <= set(runs()[0].data.metrics)


def test_a_result_that_is_too_good_gives_a_warning(dataset, quick_command, monkeypatch, capsys):
    result = {"pr_auc": 0.99, "caught_24h": 1.0, "mule_share": 0.01}
    monkeypatch.setattr(LabelledData, "evaluate", lambda *_: result)
    quick_command(["train", "--data", str(dataset)])
    assert "too easy" in capsys.readouterr().out


def test_the_dataset_folder_follows_from_level_and_seed(monkeypatch):
    asked = []
    monkeypatch.setattr(command, "train", lambda folder, test: asked.append(folder.as_posix()))
    command.main(["train", "--level", "2", "--seed", "7"])
    assert asked == ["data/sim/level2_seed7"]


def test_a_dataset_that_starts_on_another_day_is_rejected(dataset, tmp_path):
    for file in dataset.iterdir():
        (tmp_path / file.name).write_bytes(file.read_bytes())
    meta = json.loads((dataset / "meta.json").read_text(encoding="utf-8"))
    meta["start_ts"] = "2026-06-02 00:00:00"
    (tmp_path / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(ValueError, match="2026-06-02"):
        LabelledData(tmp_path)
