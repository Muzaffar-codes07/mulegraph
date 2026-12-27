"""Tests for innocent look-alike accounts and patterns (#110)."""

from __future__ import annotations

from mulegraph.eval.labels import MULE_ROLES
from mulegraph.sim import SimConfig, World


def test_lookalike_count() -> None:
    for toy, n_accounts, days in ((True, 200, 14), (False, 2_000, 45)):
        cfg = SimConfig.for_level(3, seed=42, toy=toy, n_accounts=n_accounts, days=days)
        out = World(cfg).run()
        roles = out.truth.accounts
        n_mules = int(roles["role"].isin(MULE_ROLES).sum())
        lookalikes = roles[roles["role"] == "lookalike"]

        assert n_mules > 0
        assert len(lookalikes) >= n_mules
        assert lookalikes["ring_id"].isna().all()
        assert lookalikes["recruited_at"].isna().all()
        assert lookalikes["first_scam_in_at"].isna().all()

        # Look-alikes appear in payment traffic and never carry a scam case ID.
        look_ids = set(lookalikes["account_id"])
        pay = out.payments.merge(out.truth.payments, on="txn_id", validate="one_to_one")
        sent = pay[pay["src_account"].isin(look_ids)]
        recv = pay[pay["dst_account"].isin(look_ids)]
        assert not sent.empty
        assert not recv.empty
        assert sent["scam_case_id"].isna().all()


def test_lookalikes_cover_all_patterns_and_round_payments() -> None:
    cfg = SimConfig.for_level(3, seed=42, toy=True)
    out = World(cfg).run()
    acc = out.accounts.merge(out.truth.accounts, on="account_id", validate="one_to_one")
    look = acc[acc["role"] == "lookalike"]
    assert "shopkeeper" in set(look["persona"])
    assert "salaried" in set(look["persona"])

    p2p = out.payments[out.payments["channel"] == "P2P"]
    round_1k = int((p2p["amount_paise"] % 100_000 == 0).sum())
    assert round_1k > 0
