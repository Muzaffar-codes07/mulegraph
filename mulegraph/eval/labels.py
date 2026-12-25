"""Which accounts count as mules at a checkpoint.

An account that becomes a mule is left out until its first scam money arrives. That covers
the time before it is recruited, and also the time between recruitment and the first money:
it has done nothing wrong yet, but it isn't an ordinary account either.
"""

import pandas as pd

MULE_ROLES = ("mule_l1", "mule_l2", "cashout")


def labels_at(
    accounts_truth: pd.DataFrame, account_ids: pd.Index, checkpoint: pd.Timestamp
) -> pd.Series:
    """1 for a mule and 0 for anyone else, for Checkpoint.labels.

    Pass the index of the features as account_ids. The result has fewer accounts when some
    are left out, so train on features.loc[labels.index].
    """
    known = accounts_truth.set_index("account_id").loc[account_ids]
    mule = known["role"].isin(MULE_ROLES)
    # An empty time compares as False, so a mule that never received scam money stays out.
    has_scam_money = known["first_scam_in_at"] <= checkpoint
    return mule[~mule | has_scam_money].astype("int64").rename("label")
