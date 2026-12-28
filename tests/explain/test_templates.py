import numpy as np
import pandas as pd
import pytest

from mulegraph.explain.templates import NETWORK_PATTERN, TEMPLATES, render
from mulegraph.io import FEATURE_COLUMNS


def test_every_feature_has_a_template():
    assert set(TEMPLATES) == set(FEATURE_COLUMNS)


def test_every_feature_renders_with_values_and_with_nan():
    sample = pd.Series(
        {
            "in_count_24h": 4.0,
            "out_count_24h": 3.0,
            "in_amt_24h": float(np.log1p(120_000)),
            "out_amt_24h": float(np.log1p(95_000)),
            "in_amt_7d": float(np.log1p(250_000)),
            "out_amt_7d": float(np.log1p(210_000)),
            "pass_through_24h": 0.89,
            "dwell_median_min": 22.0,
            "new_senders_24h": 9.0,
            "uniq_cp_7d": 12.0,
            "fan_in_7d": 8.0,
            "fan_out_7d": 5.0,
            "night_share_7d": 0.35,
            "round_share_7d": 0.6,
            "account_age_days": 14.0,
            "dormant_days_before": 25.0,
            "cross_bank_share_7d": 0.67,
            "balance_ratio": 0.15,
        }
    )
    factors = [{"feature": name, "value": sample[name], "shap": 0.1} for name in FEATURE_COLUMNS]
    sentences = render(factors, sample)
    assert len(sentences) == len(FEATURE_COLUMNS)
    for name, text in zip(FEATURE_COLUMNS, sentences, strict=True):
        assert text
        assert name not in text
        assert "nan" not in text.lower()

    empty = pd.Series({name: np.nan for name in FEATURE_COLUMNS})
    nan_factors = [{"feature": name, "value": np.nan, "shap": 0.0} for name in FEATURE_COLUMNS]
    nan_sentences = render(nan_factors, empty)
    assert len(nan_sentences) == len(FEATURE_COLUMNS)
    for text in nan_sentences:
        assert text
        assert "nan" not in text.lower()


def test_converts_log_amounts_to_indian_rupees():
    features = pd.Series(
        {
            "in_amt_24h": float(np.log1p(120_000)),
            "out_amt_24h": float(np.log1p(50_000)),
            "in_amt_7d": float(np.log1p(1_234_567)),
            "out_amt_7d": float(np.log1p(0)),
        }
    )
    factors = [
        {"feature": "in_amt_24h", "value": features["in_amt_24h"], "shap": 0.2},
        {"feature": "out_amt_24h", "value": features["out_amt_24h"], "shap": 0.1},
        {"feature": "in_amt_7d", "value": features["in_amt_7d"], "shap": 0.15},
        {"feature": "out_amt_7d", "value": features["out_amt_7d"], "shap": -0.05},
    ]
    assert render(factors, features) == [
        "Received ₹1,20,000 in the last 24 hours",
        "Sent ₹50,000 in the last 24 hours",
        "Received ₹12,34,567 in the last 7 days",
        "Sent ₹0 in the last 7 days",
    ]


def test_handles_empty_and_zero_values():
    features = pd.Series(
        {
            "dwell_median_min": np.nan,
            "pass_through_24h": 0.75,
            "out_count_24h": 0.0,
            "night_share_7d": 0.0,
            "dormant_days_before": 0.0,
        }
    )
    factors = [
        {"feature": "dwell_median_min", "value": np.nan, "shap": -0.1},
        {"feature": "pass_through_24h", "value": 0.75, "shap": 0.2},
        {"feature": "out_count_24h", "value": 0.0, "shap": -0.05},
        {"feature": "night_share_7d", "value": 0.0, "shap": -0.05},
        {"feature": "dormant_days_before", "value": 0.0, "shap": -0.02},
    ]
    assert render(factors, features) == [
        "Never forwarded money out after receiving it",
        "Sent 75% of incoming money out in the last 24 hours",
        "Sent no payments in the last 24 hours",
        "No payments between midnight and 5 am",
        "Active with no dormant gap before this week",
    ]


def test_five_realistic_examples():
    features = pd.Series({"pass_through_24h": 0.89, "dwell_median_min": 22.0})
    factors = [
        {"feature": "new_senders_24h", "value": 9, "shap": 0.42},
        {"feature": "pass_through_24h", "value": 0.89, "shap": 0.35},
        {"feature": "network_pattern", "value": 0, "shap": 0.24},
        {"feature": "cross_bank_share_7d", "value": 0.67, "shap": 0.12},
        {"feature": "dormant_days_before", "value": 28, "shap": 0.09},
    ]
    assert render(factors, features) == [
        "Received money from 9 new senders in the last 24 hours",
        "Sent 89% of incoming money out within 22 minutes",
        NETWORK_PATTERN,
        "67% of counterparties are at other banks",
        "Quiet for 28 days before this week's activity",
    ]


def test_unknown_feature_raises():
    with pytest.raises(KeyError):
        render([{"feature": "not_a_feature", "value": 1, "shap": 0.1}], pd.Series(dtype=float))
