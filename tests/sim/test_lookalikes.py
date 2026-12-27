"""Tests for innocent look-alike accounts, patterns, and round normal payments (#110)."""

from __future__ import annotations

import pandas as pd

from mulegraph.days import day_of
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

        look_ids = set(lookalikes["account_id"])
        pay = out.payments.merge(out.truth.payments, on="txn_id", validate="one_to_one")
        sent = pay[pay["src_account"].isin(look_ids)]
        recv = pay[pay["dst_account"].isin(look_ids)]
        assert not sent.empty
        assert not recv.empty
        assert sent["scam_case_id"].isna().all()


def test_lookalike_patterns_and_day_spread() -> None:
    cfg = SimConfig.for_level(3, seed=42, n_accounts=2_000, n_banks=8, days=45)
    out = World(cfg).run()
    acc = out.accounts.merge(out.truth.accounts, on="account_id", validate="one_to_one")
    look = acc[acc["role"] == "lookalike"]
    look_ids = set(look["account_id"])
    merchants = set(acc[acc["persona"] == "merchant"]["account_id"])
    pay = out.payments.assign(day=out.payments["ts"].map(lambda ts: day_of(ts, n_days=45)))

    # Active look-alikes are spread across every test day (31-45).
    active_test_days = set(
        pay.loc[
            (pay["day"] >= 31)
            & (pay["src_account"].isin(look_ids) | pay["dst_account"].isin(look_ids)),
            "day",
        ]
    )
    assert active_test_days == set(range(31, 46))

    # 1. Shopkeeper look-alikes forward most of afternoon takings to a supplier within 4h.
    shop_looks = set(look[look["persona"] == "shopkeeper"]["account_id"])
    assert shop_looks
    shop_fwds = 0
    for shop in shop_looks:
        inflows = pay[
            (pay["dst_account"] == shop)
            & (pay["channel"] == "P2M")
            & (pay["ts"].dt.hour.isin([16, 17]))
        ]
        outflows = pay[
            (pay["src_account"] == shop)
            & (pay["dst_account"].isin(merchants))
            & (pay["channel"] == "P2P")
        ]
        for day, grp in inflows.groupby("day"):
            if len(grp) < 5:
                continue
            last_in = grp["ts"].max()
            near = outflows[
                (outflows["day"] == day)
                & (outflows["ts"] > last_in)
                & (outflows["ts"] <= last_in + pd.Timedelta(hours=4))
            ]
            if not near.empty and int(near["amount_paise"].sum()) >= int(
                grp["amount_paise"].sum() * 0.75
            ):
                shop_fwds += 1
    assert shop_fwds >= len(shop_looks)

    # 2. Festival / society collections: >= 6 round inflows (11:00-13:59) -> lump P2M payout.
    non_shop = look_ids - shop_looks
    collections_seen = 0
    for hub in non_shop:
        ins = pay[
            (pay["dst_account"] == hub)
            & (pay["channel"] == "P2P")
            & (pay["ts"].dt.hour.isin([11, 12, 13]))
            & (pay["amount_paise"] % 50_000 == 0)
        ]
        outs = pay[(pay["src_account"] == hub) & (pay["channel"] == "P2M")]
        for day, grp in ins.groupby("day"):
            if grp["src_account"].nunique() >= 6:
                lump = outs[(outs["day"] == day) & (outs["ts"] > grp["ts"].max())]
                if not lump.empty and int(lump["amount_paise"].max()) >= int(
                    grp["amount_paise"].sum() * 0.9
                ):
                    collections_seen += 1
                    break
    assert collections_seen >= 1

    # 3. Group bill-splits: >= 4 round inflows in 19:00 -> P2M settlement within 90m.
    splits_seen = 0
    for hub in non_shop:
        ins = pay[
            (pay["dst_account"] == hub)
            & (pay["channel"] == "P2P")
            & (pay["ts"].dt.hour == 19)
            & (pay["amount_paise"] % 50_000 == 0)
        ]
        outs = pay[(pay["src_account"] == hub) & (pay["channel"] == "P2M")]
        for day, grp in ins.groupby("day"):
            if grp["src_account"].nunique() >= 4:
                last_in = grp["ts"].max()
                paid = outs[
                    (outs["day"] == day)
                    & (outs["ts"] > last_in)
                    & (outs["ts"] <= last_in + pd.Timedelta(minutes=90))
                ]
                if not paid.empty and int(paid["amount_paise"].max()) >= int(
                    grp["amount_paise"].sum() * 0.9
                ):
                    splits_seen += 1
                    break
    assert splits_seen >= 1

    # 4. Salary-day bursts: salaried look-alikes send >= 4 round P2P transfers on day 1 or 31.
    sal_looks = set(look[look["persona"] == "salaried"]["account_id"])
    bursts = pay[
        pay["src_account"].isin(sal_looks)
        & pay["day"].isin([1, 31])
        & (pay["channel"] == "P2P")
        & pay["ts"].dt.hour.isin([13, 14, 15, 16])
        & (pay["amount_paise"] % 100_000 == 0)
    ]
    assert (bursts.groupby(["src_account", "day"]).size() >= 4).sum() >= 1


def test_normal_p2p_has_round_amounts_and_small_payments_stay_small() -> None:
    cfg = SimConfig.for_level(3, seed=42, n_accounts=2_000, n_banks=8, days=45)
    out = World(cfg).run()
    acc = out.accounts.merge(out.truth.accounts, on="account_id", validate="one_to_one")
    normal_ids = set(acc[acc["role"] == "normal"]["account_id"])
    student_ids = set(acc[(acc["role"] == "normal") & (acc["persona"] == "student")]["account_id"])

    p2p = out.payments[
        (out.payments["channel"] == "P2P") & out.payments["src_account"].isin(normal_ids)
    ]
    large_p2p = p2p[p2p["amount_paise"] >= 100_000]
    assert not large_p2p.empty
    assert float((large_p2p["amount_paise"] % 100_000 == 0).mean()) > 0.25

    student_p2p = p2p[p2p["src_account"].isin(student_ids)]
    assert float(student_p2p["amount_paise"].median()) < 50_000
