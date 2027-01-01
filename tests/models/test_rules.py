import numpy as np
import pandas as pd
import pytest

from mulegraph.io import FEATURE_COLUMNS
from mulegraph.models import rules
from mulegraph.models.base import BaseScorer, Checkpoint
from mulegraph.models.rules import RulesScorer

FIXED_THRESHOLDS = {
    "PASS_THROUGH_MIN": 0.8,
    "DWELL_MAX_MIN": 60,
    "NEW_SENDERS_MIN": 5,
    "DORMANT_DAYS_MIN": 20,
    "BIG_IN_RUPEES": 50_000,
    "FAN_OUT_MIN": 4,
    "ROUND_SHARE_MIN": 0.5,
}


@pytest.fixture
def fixed_thresholds(monkeypatch):
    for name, value in FIXED_THRESHOLDS.items():
        monkeypatch.setattr(rules, name, value)


QUIET = {
    "pass_through_24h": 0.0,
    "dwell_median_min": np.nan,
    "new_senders_24h": 0.0,
    "dormant_days_before": 0.0,
    "in_amt_24h": np.log1p(1_000),
    "fan_out_7d": 0.0,
    "round_share_7d": 0.0,
}


def toy() -> Checkpoint:
    """Five accounts: quiet, R1 only, R2 only, R3 only, and all four rules."""
    rows = {
        "quiet": {},
        "r1": {"pass_through_24h": 0.9, "dwell_median_min": 30},
        "r2": {"new_senders_24h": 5, "in_amt_24h": np.log1p(5_000)},
        "r3": {"dormant_days_before": 20, "in_amt_24h": np.log1p(50_000)},
        "all": {
            "pass_through_24h": 1.0,
            "dwell_median_min": 5,
            "new_senders_24h": 8,
            "dormant_days_before": 30,
            "in_amt_24h": np.log1p(90_000),
            "fan_out_7d": 4,
            "round_share_7d": 0.75,
        },
    }
    frame = pd.DataFrame([{**QUIET, **r} for r in rows.values()], index=list(rows))
    frame = frame.reindex(columns=list(FEATURE_COLUMNS))
    frame.index.name = "account_id"
    return Checkpoint(ts=pd.Timestamp(2026, 7, 1, 12), features=frame)


def test_rules_on_toy(fixed_thresholds):
    cp = toy()
    scorer = RulesScorer()
    assert isinstance(scorer, BaseScorer)
    assert scorer.name == "rules"
    scorer.fit([cp], [])
    fired = scorer.rules(cp.features)
    assert fired.sum(axis=1).tolist() == [0, 1, 1, 1, 4]
    assert fired.loc["all"].all()
    scores = scorer.score(cp)
    assert scores.index.equals(cp.features.index)
    assert scores.between(0, 1).all()
    assert scores["quiet"] < scores["r1"] < scores["all"]
    assert scores["all"] > 0.99
    # One rule each, so the one that received most ranks first.
    assert scores["r3"] > scores["r2"] > scores["r1"]


def test_thresholds_are_inclusive(fixed_thresholds):
    cp = toy()
    f = cp.features
    f.loc["quiet", ["pass_through_24h", "dwell_median_min"]] = [0.8, 60]
    f.loc["r1", ["pass_through_24h", "dwell_median_min"]] = [0.79, 30]
    fired = RulesScorer().rules(f)
    assert fired.loc["quiet", "R1"]
    assert not fired.loc["r1", "R1"]


def test_r3_needs_both_dormancy_and_money(fixed_thresholds):
    cp = toy()
    f = cp.features
    f.loc["quiet", ["dormant_days_before", "in_amt_24h"]] = [19, np.log1p(90_000)]
    f.loc["r1", ["dormant_days_before", "in_amt_24h"]] = [25, np.log1p(49_999)]
    fired = RulesScorer().rules(f)
    assert not fired.loc["quiet", "R3"]
    assert not fired.loc["r1", "R3"]


def test_missing_values_never_fire_a_rule():
    cp = toy()
    cp.features.loc["quiet"] = np.nan
    scorer = RulesScorer()
    assert not scorer.rules(cp.features).loc["quiet"].any()
    assert scorer.score(cp).between(0, 1).all()
