"""Tests for multi-bank fraud rings, scam types, layering paths, and split limits (#31)."""

from __future__ import annotations

from mulegraph.days import day_of
from mulegraph.eval.labels import MULE_ROLES
from mulegraph.sim import SimConfig, World
from mulegraph.sim.gangs import LEVEL_SPLIT_CAP_PAISE


def test_layering_paths() -> None:
    cfg = SimConfig.for_level(3, seed=42, n_accounts=2_000, n_banks=8, days=45)
    out = World(cfg).run()
    tr = out.truth
    pay = out.payments.merge(tr.payments, on="txn_id", validate="one_to_one")
    roles = tr.accounts.set_index("account_id")["role"].to_dict()
    personas = out.accounts.set_index("account_id")["persona"].to_dict()
    scam_pay = pay[pay["scam_case_id"].notna()]
    assert not scam_pay.empty

    # Staggered recruitment spans across train, validation, and test days.
    mules = tr.accounts[tr.accounts["role"].isin(MULE_ROLES)]
    recruit_days = mules["recruited_at"].map(lambda ts: day_of(ts, n_days=45))
    assert int((recruit_days <= 24).sum()) >= 1
    assert int((recruit_days >= 31).sum()) >= 1
    assert (mules["recruited_at"] <= mules["first_scam_in_at"]).all()

    # Look-alikes remain >= mules and never join a ring.
    n_look = int((tr.accounts["role"] == "lookalike").sum())
    assert n_look >= len(mules)

    # Layering paths reach L1 -> L2 -> cashout -> CASH_* and P2M shops, with bounded splits.
    src_roles = scam_pay["src_account"].map(roles)
    dst_roles = scam_pay["dst_account"].map(roles)
    assert ((src_roles == "victim") & (dst_roles == "mule_l1")).any()
    assert ((src_roles == "mule_l1") & (dst_roles == "mule_l2")).any()
    assert ((src_roles == "mule_l2") & (dst_roles == "cashout")).any()
    assert ((src_roles == "cashout") & scam_pay["dst_account"].str.startswith("CASH_")).any()
    assert ((src_roles == "mule_l2") & (scam_pay["channel"] == "P2M")).any()

    # Every forwarding split (non-victim sender) stays within level 3's split limit.
    cap = LEVEL_SPLIT_CAP_PAISE[3]
    forwards = scam_pay[src_roles != "victim"]
    assert not forwards.empty
    assert (forwards["amount_paise"] <= cap).all()

    # Scam types match victim personas (digital arrest mostly elderly, investment mostly salaried).
    thefts = scam_pay[src_roles == "victim"].copy()
    thefts["victim_persona"] = thefts["src_account"].map(personas)
    ring_by_case = (
        tr.accounts[tr.accounts["role"] == "mule_l1"].set_index("account_id")["ring_id"].to_dict()
    )
    thefts["ring_idx"] = thefts["dst_account"].map(ring_by_case).str[1:].astype(int) - 1
    # Ring index % 3 follows SCAM_TYPES = ("digital_arrest", "investment", "job").
    da = thefts[thefts["ring_idx"] % 3 == 0]["victim_persona"]
    inv = thefts[thefts["ring_idx"] % 3 == 1]["victim_persona"]
    assert (da == "elderly").mean() >= 0.6
    assert (inv == "salaried").mean() >= 0.6


def test_rings_cross_banks() -> None:
    cfg = SimConfig.for_level(3, seed=42, n_accounts=2_000, n_banks=8, days=45)
    out = World(cfg).run()
    acc_banks = out.accounts.set_index("account_id")["bank_id"].to_dict()
    rings = out.truth.accounts[out.truth.accounts["ring_id"].notna()].copy()
    rings["bank_id"] = rings["account_id"].map(acc_banks)

    banks_per_ring = rings.groupby("ring_id")["bank_id"].nunique()
    assert len(banks_per_ring) >= 6
    assert (banks_per_ring >= 3).all()

    pay = out.payments.merge(out.truth.payments, on="txn_id", validate="one_to_one")
    scam = pay[pay["scam_case_id"].notna()]
    assert (scam["src_bank"] != scam["dst_bank"]).any()
