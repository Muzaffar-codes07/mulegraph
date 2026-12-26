"""XGBoost as MuleGraph and the per-account baseline both use it.

They share this code and its settings, but not always the training rows: MuleGraph's XGBoost
sees only the later part of the training time. It doesn't need PyTorch.
"""

from pathlib import Path

import pandas as pd
import yaml
from xgboost import XGBClassifier

CONFIG = Path(__file__).resolve().parents[2] / "configs" / "model.yaml"


def fit_xgboost(
    x: pd.DataFrame, y: pd.Series, val_x: pd.DataFrame, val_y: pd.Series
) -> XGBClassifier:
    """Train on x and y, where y is 1 for a mule. Empty features are fine.

    The validation data changes nothing in the model. evals_result() has its PR-AUC per tree.
    """
    mules = y.sum()
    if not mules:
        raise ValueError("the XGBoost training data has no mule in it")
    settings = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))["xgboost"]
    model = XGBClassifier(**settings, scale_pos_weight=(len(y) - mules) / mules)
    return model.fit(x, y, eval_set=[(val_x, val_y)], verbose=False)
