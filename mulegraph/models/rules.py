"""The rules baseline: the simple checks a bank would use today (#104, rules R1 to R4)."""

import numpy as np
import pandas as pd

from mulegraph.models.base import Checkpoint

# Tuned in #46: best of 40 random tries (two searches of 20) on validation days 25-30, by mean
# PR-AUC over seeds 42-44 of level 3: 0.218, against 0.118 with the first search's settings.
PASS_THROUGH_MIN = 0.87
DWELL_MAX_MIN = 120
# Infinite turns R2 off: on the validation days no mule has more than 3 new senders in 24 hours,
# so R2 only raised false alarms (#46).
NEW_SENDERS_MIN = float("inf")
# #41 started at 20 days. Tuning chose 11: on days 25 and 26 no account can have been dormant
# for 20 days yet, so the validation days favour a lower number.
DORMANT_DAYS_MIN = 11
BIG_IN_RUPEES = 10_000
# At 12, R4 never fires on the validation days: it flags no account at all, mule or not (#46).
# With R2 off too, the tuned baseline really uses only two rules, R1 and R3.
FAN_OUT_MIN = 12
ROUND_SHARE_MIN = 0.58

# Weight of the tie-break. Under 1/4, so it can never lift an account past one more rule.
TIE_WEIGHT = 1e-3


class RulesScorer:
    """Score = (R1 + R2 + R3 + R4) / 4, with ties broken by how much came in over 24 hours.

    R1: passes on at least 87% of what came in, and holds it 120 minutes or less.
    R2: many new senders in 24 hours. Off with the tuned settings (NEW_SENDERS_MIN is infinite).
    R3: dormant for 11 days or more, then at least 10,000 rupees received within 24 hours.
    R4: sent to at least 12 accounts, in round amounts (at least 58%). The features only have
        7-day versions (`fan_out_7d`, `round_share_7d`), so this uses the 7 days up to the
        checkpoint. At 12 it never fires on the validation days: it flags no account at all,
        mule or not.

    With the tuned settings only R1 and R3 do any work. R2 is off and R4 never fires.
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
