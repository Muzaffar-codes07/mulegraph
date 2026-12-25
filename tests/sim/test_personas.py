"""Tests for persona distributions, habits, timing jitter, and recurring contacts (#30 / B06)."""

from __future__ import annotations

import pandas as pd

from mulegraph.days import DAY_1
from mulegraph.sim import SimConfig, World


def test_persona_mix() -> None:
    cfg = SimConfig.for_level(3, seed=42, n_accounts=2_000, n_banks=8, days=10)
    out = World(cfg).run()

    sinks = out.accounts[out.accounts["persona"] == "cash_sink"]
    assert len(sinks) == 8
    # Cash sinks must look established (not opened on Day 1)
    assert (sinks["opened_at"] <= DAY_1 - pd.Timedelta(days=365)).all()

    reg = out.accounts[out.accounts["persona"] != "cash_sink"]
    shares = reg["persona"].value_counts(normalize=True)
    expected = {
        "student": 0.25,
        "salaried": 0.35,
        "shopkeeper": 0.15,
        "elderly": 0.15,
        "merchant": 0.10,
    }
    for persona, target in expected.items():
        assert abs(float(shares.get(persona, 0.0)) - target) < 0.04


def test_salary_and_pension_minutes_vary() -> None:
    cfg = SimConfig.for_level(3, seed=42, toy=True)
    out = World(cfg).run()

    for channel in ("SALARY", "PENSION"):
        sub = out.payments[out.payments["channel"] == channel]
        assert not sub.empty, f"expected {channel} payments"
        assert sub["ts"].dt.minute.nunique() > 1, f"{channel} timestamps all share the same minute"


def test_diurnal_curve_quiet_at_night() -> None:
    cfg = SimConfig.for_level(3, seed=42, toy=True)
    out = World(cfg).run()
    hours = out.payments["ts"].dt.hour
    night = int(((hours >= 0) & (hours < 5)).sum())
    daytime = int(((hours >= 10) & (hours < 21)).sum())
    assert daytime > night * 5


def test_recurring_contacts_median_bounded() -> None:
    cfg = SimConfig.for_level(3, seed=42, n_accounts=2_000, n_banks=8, days=45)
    out = World(cfg).run()
    reg_ids = set(out.accounts[out.accounts["persona"] != "cash_sink"]["account_id"])
    pay = out.payments

    sent = pay.groupby("src_account")["dst_account"].apply(set).to_dict()
    recv = pay.groupby("dst_account")["src_account"].apply(set).to_dict()
    counts = sorted(len((sent.get(a, set()) | recv.get(a, set())) - {a}) for a in reg_ids)
    median_contacts = counts[len(counts) // 2]
    assert 3 <= median_contacts <= 25
