"""The rules baseline: the simple checks a bank would use today (#104, rules R1 to R4)."""

import numpy as np
import pandas as pd

from mulegraph.models.base import Checkpoint

# Tuned in #46: best of 20 random tries on validation days 25-30, mean PR-AUC over seeds 42-44
# of level 3 (0.110, against 0.020 with the first values).
PASS_THROUGH_MIN = 0.83
DWELL_MAX_MIN = 720
NEW_SENDERS_MIN = 9
# #41 set 20 days, because the 90 of the first draft can't happen in 45 days of data.
DORMANT_DAYS_MIN = 9
BIG_IN_RUPEES = 10_000
FAN_OUT_MIN = 8
ROUND_SHARE_MIN = 0.58

# Weight of the tie-break. Under 1/4, so it can never lift an account past one more rule.
TIE_WEIGHT = 1e-3


class RulesScorer:
    """Score = (R1 + R2 + R3 + R4) / 4, with ties broken by how much came in over 24 hours.

    R1: passes on at least 83% of what came in, and holds it 720 minutes or less.
    R2: at least 9 new senders in 24 hours.
    R3: dormant for 9 days or more, then at least 10,000 rupees received within 24 hours.
    R4: sent to at least 8 accounts, in round amounts (at least 58%). The features only have
        7-day versions (`fan_out_7d`, `round_share_7d`), so this uses the 7 days up to the
        checkpoint.
    """

    name = "rules"

    def fit(self, train: list[Checkpoint], val: list[Checkpoint]) -> None:
        """Nothing to learn. The thresholds above are tuned by hand in #46."""

    def rules(self, features: pd.DataFrame) -> pd.DataFrame:
        """One True/False column per rule, R1 to R4, for every account."""
        f = features
        # A missing dwell time (nothing sent on) compares as False, so R1 doesn't fire.
        r1 = (f["pass_through_24h"] >= PASS_THROUGH_MIN) & (f["dwell_median_min"] <= DWELL_MAX_MIN)
        r2 = f["new_senders_24h"] >= NEW_SENDERS_MIN
        # in_amt_24h is log1p of rupees.
        r3 = (f["dormant_days_before"] >= DORMANT_DAYS_MIN) & (
            f["in_amt_24h"] >= np.log1p(BIG_IN_RUPEES)
        )
        r4 = (f["fan_out_7d"] >= FAN_OUT_MIN) & (f["round_share_7d"] >= ROUND_SHARE_MIN)
        return pd.DataFrame({"R1": r1, "R2": r2, "R3": r3, "R4": r4}, index=f.index)

    def score(self, cp: Checkpoint) -> pd.Series:
        hits = self.rules(cp.features).sum(axis=1) / 4
        tie = cp.features["in_amt_24h"].fillna(0).rank(pct=True)
        score = hits * (1 - TIE_WEIGHT) + tie * TIE_WEIGHT
        return score.clip(0, 1).rename("score")
