import subprocess
import sys

import numpy as np
import pandas as pd
import pytest
import yaml

from mulegraph.models.boosting import CONFIG, fit_xgboost

X = pd.DataFrame({"in_amt_24h": np.arange(40.0), "dwell_median_min": [np.nan, 5.0] * 20})
Y = pd.Series([0] * 30 + [1] * 10)


def test_it_uses_the_settings_from_the_plan():
    configured = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))["xgboost"]
    model = fit_xgboost(X, Y, X, Y)
    found = model.get_params()
    assert {name: found[name] for name in configured} == configured
    assert found["scale_pos_weight"] == 3  # 30 clean accounts for 10 mules


def test_empty_features_are_allowed():
    model = fit_xgboost(X, Y, X, Y)
    score = model.predict_proba(X)[:, 1]
    assert score[:30].max() < score[30:].min()


def test_the_validation_data_is_only_measured():
    # With the labels turned around, the measured PR-AUC falls and the model stays the same.
    right, wrong = fit_xgboost(X, Y, X, Y), fit_xgboost(X, Y, X, 1 - Y)
    last = [m.evals_result()["validation_0"]["aucpr"][-1] for m in (right, wrong)]
    assert last[0] > last[1]
    assert (right.predict_proba(X) == wrong.predict_proba(X)).all()


def test_training_data_without_a_mule_is_an_error():
    with pytest.raises(ValueError, match="no mule"):
        fit_xgboost(X, Y * 0, X, Y)


def test_the_baseline_can_use_it_without_pytorch():
    code = "import sys, mulegraph.models.boosting; sys.exit('torch' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0
