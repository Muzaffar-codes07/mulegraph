import json
import shutil
from dataclasses import replace
from pathlib import Path

import mlflow
import pandas as pd
import pyarrow.parquet as pq
import pytest

from mulegraph import io
from mulegraph.days import DAY_1
from mulegraph.eval.data import LabelledData
from mulegraph.models import __main__ as training
from mulegraph.models.graphsage import load_settings
from mulegraph.models.hybrid import MuleGraphScorer
from mulegraph.models.per_account import PerAccountScorer
from mulegraph.models.rules import RulesScorer
from mulegraph.queue import alerted_before, queue_at
from mulegraph.score import __main__ as command
from mulegraph.score.hourly import write_scores
from mulegraph.truth import ACCOUNTS_TRUTH

# The dataset has 12 days, so the test days are 9 to 12.
TEST_HOURS = pd.date_range(DAY_1 + pd.Timedelta(days=8), periods=97, freq="h")[1:]
CASH_MACHINES = ["CASH_A", "CASH_B"]


class Newest(RulesScorer):
    """Gives newer accounts a higher score. It remembers which hours it was asked for."""

    def __init__(self, name: str):
        self.name = name
        self.seen = []

    def score(self, cp) -> pd.Series:
        assert cp.labels is None
        self.seen.append(cp.ts)
        return 1 / (1 + cp.features["account_age_days"])


@pytest.fixture
def folder(dataset, tmp_path):
    """A copy without the answers, because scoring must work without them."""
    copy = shutil.copytree(dataset, tmp_path / "copy")
    (copy / ACCOUNTS_TRUTH.filename).unlink()
    return copy


def test_scores_complete(folder):
    """One score for every open account but the cash machines, at every hour, for each model."""
    models = [Newest("mulegraph"), Newest("rules")]
    path = write_scores(folder, models, run_id="abc")
    scores = io.read_table(folder, io.SCORES)
    assert path == folder / "scores.parquet"
    assert models[0].seen == models[1].seen == list(TEST_HOURS)

    accounts = pd.read_parquet(folder / "accounts.parquet")
    assert (accounts["opened_at"] < DAY_1).all()
    people = set(accounts["account_id"]) - set(CASH_MACHINES)
    assert len(people) == len(accounts) - 2
    expected = pd.MultiIndex.from_product([["mulegraph", "rules"], TEST_HOURS, people])
    found = pd.MultiIndex.from_frame(scores[["model", "checkpoint_ts", "account_id"]])
    assert len(scores) == len(expected)
    assert set(found) == set(expected)


class CashFirst(Newest):
    """Gives the cash machines the highest score of all."""

    def score(self, cp) -> pd.Series:
        cash = cp.features.index.isin(CASH_MACHINES)
        assert cash.sum() == 2  # models still see them
        return super().score(cp).mask(cash, 1.0)


def test_no_alert_is_ever_about_a_cash_machine(folder):
    """Nobody can freeze one, so it must not take a place in the queue (#176)."""
    write_scores(folder, [CashFirst("rules")], run_id="abc")
    scores = io.read_table(folder, io.SCORES)
    reasons = io.read_table(folder, io.EXPLANATIONS)
    queue = queue_at(TEST_HOURS[-1], scores, alerted_before(TEST_HOURS[-1], scores), set())
    assert len(queue) == 50
    for accounts in (scores["account_id"], reasons["account_id"], queue.index):
        assert not accounts.isin(CASH_MACHINES).any()


def test_each_score_belongs_to_its_account_and_hour(folder, dataset):
    model = Newest("rules")
    write_scores(folder, [model], run_id="abc")
    scores = io.read_table(folder, io.SCORES).set_index(["checkpoint_ts", "account_id"])["score"]
    data = LabelledData(dataset)
    for ts in (TEST_HOURS[0], TEST_HOURS[50], TEST_HOURS[-1]):
        expected = model.score(data.checkpoint(ts)).drop(CASH_MACHINES).astype("float32")
        pd.testing.assert_series_equal(scores[ts], expected, check_names=False)


def test_the_file_says_which_run_made_it(folder):
    path = write_scores(folder, [Newest("mulegraph")], run_id="abc")
    assert pq.read_schema(path).metadata[b"run_id"] == b"abc"


@pytest.mark.parametrize(
    "spoil",
    [
        lambda s: s.iloc[1:],
        lambda s: s.sort_values(),
        lambda s: s.where(s.index != s.index[3]),
        lambda s: s * 1e6,
        lambda s: -s,
    ],
    ids=["missing account", "other order", "empty score", "above 1", "below 0"],
)
def test_bad_scores_are_refused_and_the_old_files_stay(folder, monkeypatch, spoil):
    old = [folder / "scores.parquet", folder / "explanations.parquet"]
    for path in old:
        path.write_bytes(b"old")
    model = Newest("rules")
    good = model.score

    def bad_in_the_end(cp):
        return spoil(good(cp)) if cp.ts == TEST_HOURS[-1] else good(cp)

    monkeypatch.setattr(model, "score", bad_in_the_end)
    with pytest.raises(ValueError, match="rules.*2026-06-13"):
        write_scores(folder, [model], run_id="new")
    assert [path.read_bytes() for path in old] == [b"old", b"old"]
    assert not (folder / "scores.tmp").exists()


def test_no_models_gives_a_clear_message(folder):
    with pytest.raises(ValueError, match="at least one model"):
        write_scores(folder, [], run_id="abc")


@pytest.fixture
def trained(folder, dataset, tmp_path, monkeypatch):
    """Two finished runs for the dataset. Returns their IDs, oldest first."""
    monkeypatch.chdir(tmp_path)
    before = mlflow.get_tracking_uri()
    mlflow.set_tracking_uri(f"sqlite:///{(tmp_path / 'mlflow.db').as_posix()}")
    ids = []
    for epochs in (1, 2):
        quick = replace(load_settings(), max_epochs=epochs)
        monkeypatch.setattr(training, "MuleGraphScorer", lambda quick=quick: MuleGraphScorer(quick))
        training.main(["train", "--data", str(dataset)])
        ids.append(mlflow.last_active_run().info.run_id)
    yield ids
    mlflow.set_tracking_uri(before)


def run_id_in(folder) -> str:
    return pq.read_schema(folder / "scores.parquet").metadata[b"run_id"].decode()


def test_the_command_scores_with_the_newest_run_or_the_one_asked_for(folder, dataset, trained):
    old, new = trained
    command.main(["--data", str(folder)])
    assert run_id_in(folder) == new
    scores = io.read_table(folder, io.SCORES)
    files = Path(mlflow.artifacts.download_artifacts(run_id=new, artifact_path="model"))
    models = [MuleGraphScorer.load(files), PerAccountScorer.load(files), RulesScorer()]
    assert set(scores["model"]) == {model.name for model in models} == set(io.MODELS)
    last = scores[scores["checkpoint_ts"] == TEST_HOURS[-1]].set_index(["model", "account_id"])
    cp = LabelledData(dataset).checkpoint(TEST_HOURS[-1])
    for model in models:
        expected = model.score(cp).drop(CASH_MACHINES).astype("float32")
        pd.testing.assert_series_equal(last["score"][model.name], expected, check_names=False)

    command.main(["--data", str(folder), "--run", old])
    assert run_id_in(folder) == old


def test_a_run_on_other_data_is_not_used(folder, trained):
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    meta["git_commit"] = "fff9999"
    (folder / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(SystemExit, match="mulegraph.models train"):
        command.main(["--data", str(folder)])
    assert not (folder / "scores.parquet").exists()


def test_a_run_from_before_the_baseline_was_saved_says_what_to_do(folder, trained, tmp_path):
    [stored] = tmp_path.glob(f"mlruns/**/{trained[-1]}/**/per_account.json")
    stored.unlink()
    with pytest.raises(SystemExit, match="mulegraph.models train"):
        command.main(["--data", str(folder)])
    assert not (folder / "scores.parquet").exists()


def test_a_run_that_failed_is_not_used(folder, trained):
    old, new = trained
    mlflow.MlflowClient().set_terminated(new, status="FAILED")
    command.main(["--data", str(folder)])
    assert run_id_in(folder) == old


def test_the_dataset_folder_follows_from_level_and_seed(monkeypatch):
    asked = []
    monkeypatch.setattr(command, "score", lambda *given: asked.append(given))
    command.main(["--level", "2", "--seed", "7"])
    assert asked == [(Path("data/sim/level2_seed7"), None)]


def test_a_dataset_that_starts_on_another_day_is_rejected(folder):
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    meta["start_ts"] = "2026-06-02 00:00:00"
    (folder / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(ValueError, match="2026-06-02"):
        write_scores(folder, [Newest("rules")], run_id="abc")
