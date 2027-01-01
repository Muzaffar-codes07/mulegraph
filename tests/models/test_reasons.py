import json
import shutil
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from mulegraph import io
from mulegraph.days import DAY_1
from mulegraph.models import rules
from mulegraph.models.base import Checkpoint
from mulegraph.models.graphsage import load_settings
from mulegraph.models.hybrid import MuleGraphScorer
from mulegraph.models.per_account import PerAccountScorer
from mulegraph.models.rules import RulesScorer
from mulegraph.queue import alerted_before, queue_at
from mulegraph.score.hourly import write_scores
from mulegraph.score.reasons import contributions, explain

NOW = pd.Timestamp("2026-07-04 20:00")


@pytest.fixture(scope="module")
def models(world) -> dict:
    trained = [
        MuleGraphScorer(replace(load_settings(), max_epochs=1)),
        PerAccountScorer(),
        RulesScorer(),
    ]
    for model in trained:
        model.fit(world.train, world.val)
    return {model.name: model for model in trained}


@pytest.fixture(scope="module")
def written(models, dataset, tmp_path_factory) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The scores and reasons of all three methods for the test days, 9 to 12."""
    folder = shutil.copytree(dataset, tmp_path_factory.mktemp("written") / "copy")
    write_scores(folder, list(models.values()), run_id="abc")
    return io.read_table(folder, io.SCORES), io.read_table(folder, io.EXPLANATIONS)


def newest(reasons: pd.DataFrame, at: pd.Timestamp) -> pd.DataFrame:
    """Each account's newest reasons up to a time, as the API looks them up."""
    past = reasons[reasons["checkpoint_ts"] <= at].sort_values("checkpoint_ts")
    return past.drop_duplicates("account_id", keep="last").set_index("account_id")


@pytest.mark.parametrize("name", io.MODELS)
def test_explanations_for_alerts(written, name):
    """At any hour, every account in the queue has 1 to 5 factors, about its best score."""
    scores, reasons = (table[table["model"] == name] for table in written)
    # The first hour, the middle and the end of a day, and the first hour of the next one.
    for hours in (1, 12, 24, 25, 40, 48, 72, 96):
        now = DAY_1 + pd.Timedelta(days=8, hours=hours)
        queue = queue_at(now, scores, alerted_before(now, scores), set())
        assert len(queue) == 50
        found = newest(reasons, now).loc[queue.index]
        assert found["factors"].map(json.loads).map(len).between(1, 5).all()
        explained = scores.set_index(["account_id", "checkpoint_ts"])["score"].loc[
            list(zip(found.index, found["checkpoint_ts"], strict=True))
        ]
        assert explained.to_list() == queue.to_list()


def test_there_are_reasons_left_when_accounts_are_closed(written):
    """Closing an account moves the next one into the queue."""
    scores, reasons = (table[table["model"] == "mulegraph"] for table in written)
    now = DAY_1 + pd.Timedelta(days=9)
    closed = set(queue_at(now, scores, set(), set(), budget=30).index)
    queue = queue_at(now, scores, set(), closed)
    assert set(queue.index) <= set(newest(reasons, now).index)


@pytest.mark.parametrize("name", ["mulegraph", "per_account"])
def test_the_contributions_of_an_account_add_up_to_its_score(models, world, name):
    cp = world.test[-1]
    score = models[name].score(cp)
    found = contributions(models[name], cp, score)
    graph = ["network_pattern"] if name == "mulegraph" else []
    assert list(found.columns) == [*io.FEATURE_COLUMNS, *graph]
    assert (found.abs().sum() > 0).sum() > 5
    start = np.log(score / (1 - score)) - found.sum(axis=1)  # the same for every account
    assert start.max() - start.min() < 0.001


def test_the_five_strongest_factors_come_first_with_the_values_of_the_account(models, world):
    model, cp = models["mulegraph"], world.test[-1]
    score = model.score(cp).nlargest(10)
    every = contributions(model, cp, score)
    empty = cp.features.isna().T
    table = explain(model, cp, score)
    assert table["account_id"].to_list() == score.index.to_list()
    assert set(table["model"]) == {"mulegraph"} and set(table["checkpoint_ts"]) == {cp.ts}
    named = set()
    for row in table.itertuples():
        factors = json.loads(row.factors)
        strongest = every.loc[row.account_id].abs().sort_values(ascending=False)
        strongest = strongest.drop(empty.index[empty[row.account_id]])
        assert [f["feature"] for f in factors] == strongest.index[:5].to_list()
        for f in factors:
            named.add(f["feature"])
            assert f["shap"] == pytest.approx(every.loc[row.account_id, f["feature"]])
            if f["feature"] == "network_pattern":
                assert f["value"] == 0
            else:
                assert f["value"] == cp.features.loc[row.account_id, f["feature"]]
    assert "network_pattern" in named and len(named) > 5


def rules_checkpoint(**features: list) -> Checkpoint:
    """Accounts that break no rule, except where the test says otherwise."""
    n = len(next(iter(features.values())))
    names = pd.Index([f"A{i:06d}" for i in range(n)], name="account_id")
    table = pd.DataFrame(0.0, index=names, columns=list(io.FEATURE_COLUMNS))
    return Checkpoint(NOW, table.assign(**features))


def reasons_of(model, cp) -> list[list[tuple]]:
    table = explain(model, cp, model.score(cp))
    return [
        [(f["feature"], f["value"], f["shap"]) for f in json.loads(t)] for t in table["factors"]
    ]


def test_the_rules_baseline_lists_the_rules_that_fired(monkeypatch):
    for name, value in {
        "PASS_THROUGH_MIN": 0.8,
        "DWELL_MAX_MIN": 60,
        "NEW_SENDERS_MIN": 5,
        "DORMANT_DAYS_MIN": 20,
        "BIG_IN_RUPEES": 50_000,
        "FAN_OUT_MIN": 4,
        "ROUND_SHARE_MIN": 0.5,
    }.items():
        monkeypatch.setattr(rules, name, value)
    big = np.log1p(60_000)
    cp = rules_checkpoint(
        pass_through_24h=[0.9, 0.9, 0, 0],
        dwell_median_min=[30, 30, np.nan, np.nan],
        new_senders_24h=[0, 6, 0, 0],
        dormant_days_before=[0, 0, 25, 0],
        in_amt_24h=[0, 0, big, 0],
        fan_out_7d=[0, 0, 0, 7],
        round_share_7d=[0, 0, 0, 0.8],
    )
    assert reasons_of(RulesScorer(), cp) == [
        [("pass_through_24h", 0.9, 0.25)],
        [("pass_through_24h", 0.9, 0.25), ("new_senders_24h", 6, 0.25)],
        [("dormant_days_before", 25, 0.25)],
        [("fan_out_7d", 7, 0.25)],
    ]


def test_without_a_broken_rule_the_reason_is_the_money_that_came_in():
    """The rules baseline fills the queue with these accounts, sorted by that amount."""
    cp = rules_checkpoint(in_amt_24h=[3.0, 5.0])
    small, large = reasons_of(RulesScorer(), cp)
    assert small == [("in_amt_24h", 3, pytest.approx(0.0005))]
    assert large == [("in_amt_24h", 5, pytest.approx(0.001))]


def test_the_text_is_about_the_strongest_factor_that_raises_the_score(monkeypatch):
    moved = pd.DataFrame(
        {"account_age_days": [-0.9], "new_senders_24h": [0.4], "in_count_24h": [0.2]},
        index=["A000000"],
    )
    monkeypatch.setattr("mulegraph.score.reasons.contributions", lambda *_: moved)
    cp = rules_checkpoint(new_senders_24h=[6], account_age_days=[900], in_count_24h=[7])
    [row] = explain(RulesScorer(), cp, pd.Series([0.9], index=["A000000"])).itertuples()
    assert [f["feature"] for f in json.loads(row.factors)] == list(moved.columns)
    assert row.text == "Received money from 6 new senders in the last 24 hours"


def test_every_alert_has_a_sentence(written):
    """The same words as on the account page, not the name of a feature."""
    texts = written[1]["text"]
    assert texts.str.contains(" ").all()
    assert not texts.str.contains("|".join([*io.FEATURE_COLUMNS, "network_pattern"])).any()


def test_a_factor_without_a_value_is_left_out(monkeypatch):
    """The file format wants a number, and JSON has no NaN."""
    moved = pd.DataFrame({"dwell_median_min": [0.4], "in_count_24h": [0.2]}, index=["A000000"])
    monkeypatch.setattr("mulegraph.score.reasons.contributions", lambda *_: moved)
    cp = rules_checkpoint(dwell_median_min=[np.nan], in_count_24h=[7])
    [row] = explain(RulesScorer(), cp, pd.Series([0.9], index=["A000000"])).itertuples()
    assert json.loads(row.factors) == [{"feature": "in_count_24h", "value": 7, "shap": 0.2}]
