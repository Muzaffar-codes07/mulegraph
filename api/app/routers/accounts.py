"""Account profile and payment graph endpoints: GET /accounts/{id} and /graph (#117 / #103)."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Annotated

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from api.app.auth import get_current_user
from api.app.db import get_db
from api.app.models import (
    AccountRow,
    CaseRow,
    DatasetRow,
    ExplanationRow,
    PaymentRow,
    ScoreRow,
    UserRow,
)
from api.app.schemas import (
    AccountGraphResponse,
    AccountResponse,
    GraphEdgeItem,
    GraphNodeItem,
    ReasonItem,
    RecentPaymentItem,
)
from mulegraph.explain.templates import render
from mulegraph.io import MODELS

router = APIRouter(prefix="/accounts", tags=["accounts"])

DEFAULT_RECENT_PAYMENTS_LIMIT = 50
MAX_GRAPH_NODES = 300
MIN_GRAPH_HOPS = 1
MAX_GRAPH_HOPS = 4


def _parse_at(at: str | None) -> datetime | None:
    if at is None or not at.strip():
        return None
    try:
        dt = datetime.fromisoformat(at.strip())
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid timestamp {at!r}",
        ) from err
    if dt.tzinfo is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid simulated timestamp {at!r}",
        )
    return dt


def _require_active_account(
    db: Session, account_id: str, model: str
) -> tuple[DatasetRow, AccountRow]:
    if model not in MODELS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown model {model!r}; expected one of {MODELS}",
        )
    dataset = db.scalar(select(DatasetRow).where(DatasetRow.active.is_(True)))
    if dataset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active dataset loaded",
        )
    account = db.scalar(
        select(AccountRow).where(
            AccountRow.level == dataset.level,
            AccountRow.account_id == account_id,
        )
    )
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Account {account_id!r} not found",
        )
    return dataset, account


def _latest_scores(
    db: Session,
    level: int,
    model: str,
    account_ids: list[str] | set[str],
    at_dt: datetime | None,
) -> dict[str, float]:
    if not account_ids:
        return {}
    stmt = (
        select(ScoreRow.account_id, ScoreRow.score)
        .where(
            ScoreRow.level == level,
            ScoreRow.model == model,
            ScoreRow.account_id.in_(account_ids),
        )
        .order_by(ScoreRow.checkpoint_ts.desc())
    )
    if at_dt is not None:
        stmt = stmt.where(ScoreRow.checkpoint_ts <= at_dt)
    scores: dict[str, float] = {}
    for acc_id, val in db.execute(stmt).all():
        scores.setdefault(acc_id, float(val))
    return scores


def _case_statuses(db: Session, level: int, account_ids: list[str] | set[str]) -> dict[str, str]:
    if not account_ids:
        return {}
    return dict(
        db.execute(
            select(CaseRow.account_id, CaseRow.status).where(
                CaseRow.level == level,
                CaseRow.account_id.in_(account_ids),
            )
        ).all()
    )


def _fallback_bank(account_id: str) -> str:
    if account_id.startswith("CASH_") and len(account_id) == 6:
        return account_id[-1]
    return ""


@router.get("/{account_id}", response_model=AccountResponse)
def get_account(
    account_id: str,
    _user: Annotated[UserRow, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    at: Annotated[str | None, Query()] = None,
    model: Annotated[str, Query()] = "mulegraph",
) -> AccountResponse:
    at_dt = _parse_at(at)
    dataset, account = _require_active_account(db, account_id, model)

    in_stmt = select(func.coalesce(func.sum(PaymentRow.amount_paise), 0)).where(
        PaymentRow.level == dataset.level,
        PaymentRow.dst_account == account_id,
    )
    out_stmt = select(func.coalesce(func.sum(PaymentRow.amount_paise), 0)).where(
        PaymentRow.level == dataset.level,
        PaymentRow.src_account == account_id,
    )
    if at_dt is not None:
        in_stmt = in_stmt.where(PaymentRow.ts <= at_dt)
        out_stmt = out_stmt.where(PaymentRow.ts <= at_dt)

    inflow = int(db.scalar(in_stmt) or 0)
    outflow = int(db.scalar(out_stmt) or 0)
    balance_paise = int(account.initial_balance_paise) + inflow - outflow

    score = _latest_scores(db, dataset.level, model, [account_id], at_dt).get(account_id, 0.0)
    case_status = _case_statuses(db, dataset.level, [account_id]).get(account_id, "NEW")

    exp_stmt = (
        select(ExplanationRow)
        .where(
            ExplanationRow.level == dataset.level,
            ExplanationRow.model == model,
            ExplanationRow.account_id == account_id,
        )
        .order_by(ExplanationRow.checkpoint_ts.desc())
        .limit(1)
    )
    if at_dt is not None:
        exp_stmt = exp_stmt.where(ExplanationRow.checkpoint_ts <= at_dt)
    exp_row = db.scalar(exp_stmt)

    reasons: list[ReasonItem] = []
    if exp_row is not None and exp_row.factors:
        factors = exp_row.factors
        features = pd.Series(
            {
                str(f["feature"]): f.get("value")
                for f in factors
                if isinstance(f, dict) and f.get("feature")
            },
            dtype=float,
        )
        sentences = render(factors, features)
        for factor, sentence in zip(factors, sentences, strict=True):
            raw_val = factor.get("value")
            raw_shap = factor.get("shap")
            reasons.append(
                ReasonItem(
                    text=sentence,
                    feature=str(factor.get("feature", "")),
                    value=0.0 if raw_val is None or raw_val != raw_val else float(raw_val),
                    shap=0.0 if raw_shap is None or raw_shap != raw_shap else float(raw_shap),
                )
            )

    pay_stmt = select(PaymentRow).where(
        PaymentRow.level == dataset.level,
        or_(PaymentRow.src_account == account_id, PaymentRow.dst_account == account_id),
    )
    if at_dt is not None:
        pay_stmt = pay_stmt.where(PaymentRow.ts <= at_dt)
    pay_rows = db.scalars(
        pay_stmt.order_by(PaymentRow.ts.desc(), PaymentRow.txn_id.desc()).limit(
            DEFAULT_RECENT_PAYMENTS_LIMIT
        )
    ).all()

    recent_payments = [
        RecentPaymentItem(
            txn_id=int(p.txn_id),
            ts=p.ts,
            direction="out" if p.src_account == account_id else "in",
            counterparty=p.dst_account if p.src_account == account_id else p.src_account,
            amount_paise=int(p.amount_paise),
        )
        for p in pay_rows
    ]

    return AccountResponse(
        account_id=account.account_id,
        bank=account.bank_id,
        persona=account.persona,
        opened_at=account.opened_at,
        balance_paise=balance_paise,
        score=score,
        status=case_status,
        reasons=reasons,
        recent_payments=recent_payments,
    )


def _fetch_frontier_edges(
    db: Session,
    level: int,
    frontier: set[str],
    at_dt: datetime | None,
    seen_txns: set[int],
) -> dict[tuple[str, str], list[object]]:
    """Fetch and aggregate directed edges touching frontier without GROUP BY.

    Omitting SQL GROUP BY ensures SQLite uses ix_payments_level_src_ts and
    ix_payments_level_dst_ts even before ANALYZE has populated sqlite_stat1.
    """
    edges: dict[tuple[str, str], list[object]] = {}
    for col_filter in (PaymentRow.src_account.in_(frontier), PaymentRow.dst_account.in_(frontier)):
        stmt = select(
            PaymentRow.txn_id,
            PaymentRow.src_account,
            PaymentRow.dst_account,
            PaymentRow.amount_paise,
            PaymentRow.ts,
        ).where(PaymentRow.level == level, col_filter)
        if at_dt is not None:
            stmt = stmt.where(PaymentRow.ts <= at_dt)
        for txn_id, src, dst, amt, ts in db.execute(stmt).all():
            tid = int(txn_id)
            if tid in seen_txns:
                continue
            seen_txns.add(tid)
            key = (src, dst)
            entry = edges.get(key)
            if entry is None:
                edges[key] = [1, int(amt), ts]
            else:
                entry[0] = int(entry[0]) + 1
                entry[1] = int(entry[1]) + int(amt)
                if ts > entry[2]:
                    entry[2] = ts
    return edges


@router.get("/{account_id}/graph", response_model=AccountGraphResponse)
def get_account_graph(
    account_id: str,
    _user: Annotated[UserRow, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    hops: Annotated[int, Query()] = 2,
    at: Annotated[str | None, Query()] = None,
    model: Annotated[str, Query()] = "mulegraph",
) -> AccountGraphResponse:
    if not MIN_GRAPH_HOPS <= hops <= MAX_GRAPH_HOPS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"hops must be between {MIN_GRAPH_HOPS} and {MAX_GRAPH_HOPS}",
        )
    at_dt = _parse_at(at)
    dataset, _account = _require_active_account(db, account_id, model)

    kept_nodes: set[str] = {account_id}
    frontier: set[str] = {account_id}
    all_edges: dict[tuple[str, str], list[object]] = {}
    seen_txns: set[int] = set()

    for _ in range(hops):
        if not frontier or len(kept_nodes) >= MAX_GRAPH_NODES:
            break
        hop_edges = _fetch_frontier_edges(db, dataset.level, frontier, at_dt, seen_txns)
        for key, (cnt, amt, last_ts) in hop_edges.items():
            existing = all_edges.get(key)
            if existing is None:
                all_edges[key] = [cnt, amt, last_ts]
            else:
                existing[0] = int(existing[0]) + int(cnt)
                existing[1] = int(existing[1]) + int(amt)
                if last_ts > existing[2]:  # type: ignore[operator]
                    existing[2] = last_ts

        candidate_volume: dict[str, int] = defaultdict(int)
        for (src, dst), (_cnt, amt, _last_ts) in hop_edges.items():
            if src in frontier and dst not in kept_nodes:
                candidate_volume[dst] += int(amt)  # type: ignore[arg-type]
            if dst in frontier and src not in kept_nodes:
                candidate_volume[src] += int(amt)  # type: ignore[arg-type]

        if not candidate_volume:
            break

        remaining = MAX_GRAPH_NODES - len(kept_nodes)
        ranked = sorted(candidate_volume.items(), key=lambda item: (-item[1], item[0]))
        new_nodes = {node_id for node_id, _amt in ranked[:remaining]}
        kept_nodes.update(new_nodes)
        frontier = new_nodes

    account_rows = {
        row.account_id: row
        for row in db.scalars(
            select(AccountRow).where(
                AccountRow.level == dataset.level,
                AccountRow.account_id.in_(kept_nodes),
            )
        ).all()
    }
    scores = _latest_scores(db, dataset.level, model, kept_nodes, at_dt)
    statuses = _case_statuses(db, dataset.level, kept_nodes)

    ordered_ids = [account_id] + sorted(
        (nid for nid in kept_nodes if nid != account_id),
        key=lambda nid: (-scores.get(nid, 0.0), nid),
    )
    nodes = [
        GraphNodeItem(
            id=nid,
            bank=account_rows[nid].bank_id if nid in account_rows else _fallback_bank(nid),
            score=scores.get(nid, 0.0),
            status=statuses.get(nid, "NEW"),
            center=(nid == account_id),
        )
        for nid in ordered_ids
    ]

    kept_edges = [
        GraphEdgeItem(
            src=src,
            dst=dst,
            count=cnt,
            amount_paise=amt,
            last_ts=last_ts,
        )
        for (src, dst), (cnt, amt, last_ts) in sorted(
            all_edges.items(), key=lambda item: (-item[1][1], item[0][0], item[0][1])
        )
        if src in kept_nodes and dst in kept_nodes
    ]

    return AccountGraphResponse(nodes=nodes, edges=kept_edges)
