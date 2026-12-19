"""Account listing, account detail, 2-hop graph, and payments routes."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session

from api.app.auth import get_current_user
from api.app.db import get_db
from api.app.models import AccountRow, CaseRow, ExplanationRow, PaymentRow, ScoreRow, UserRow
from api.app.routers.datasets import get_active_level
from api.app.schemas import (
    AccountDetailResponse,
    AccountGraphResponse,
    AccountListItem,
    AccountsListResponse,
    GraphEdge,
    GraphNode,
    PaymentListItem,
    PaymentsListResponse,
    ReasonItem,
    RecentPaymentItem,
)

router = APIRouter(tags=["accounts"])


def _compute_balance(db: Session, level: int, account: AccountRow, at: datetime | None) -> int:
    in_q = select(func.coalesce(func.sum(PaymentRow.amount_paise), 0)).where(
        PaymentRow.level == level, PaymentRow.dst_account == account.account_id
    )
    out_q = select(func.coalesce(func.sum(PaymentRow.amount_paise), 0)).where(
        PaymentRow.level == level, PaymentRow.src_account == account.account_id
    )
    if at is not None:
        in_q = in_q.where(PaymentRow.ts <= at)
        out_q = out_q.where(PaymentRow.ts <= at)
    total_in = int(db.execute(in_q).scalar_one())
    total_out = int(db.execute(out_q).scalar_one())
    return int(account.initial_balance_paise) + total_in - total_out


@router.get("/accounts", response_model=AccountsListResponse)
def list_accounts(
    level: int | None = Query(default=None),
    bank: str | None = Query(default=None),
    persona: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _: UserRow = Depends(get_current_user),
) -> AccountsListResponse:
    target_level = get_active_level(db, level)
    base = select(AccountRow).where(AccountRow.level == target_level)
    cnt = select(func.count()).select_from(AccountRow).where(AccountRow.level == target_level)
    if bank:
        base = base.where(AccountRow.bank_id == bank)
        cnt = cnt.where(AccountRow.bank_id == bank)
    if persona:
        base = base.where(AccountRow.persona == persona)
        cnt = cnt.where(AccountRow.persona == persona)

    total = int(db.execute(cnt).scalar_one())
    rows = (
        db.execute(base.order_by(AccountRow.account_id).offset(offset).limit(limit)).scalars().all()
    )
    return AccountsListResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[
            AccountListItem(
                account_id=r.account_id,
                bank=r.bank_id,
                persona=r.persona,
                opened_at=r.opened_at,
                initial_balance_paise=r.initial_balance_paise,
            )
            for r in rows
        ],
    )


@router.get("/accounts/{account_id}", response_model=AccountDetailResponse)
def get_account(
    account_id: str,
    level: int | None = Query(default=None),
    model: str = Query(default="mulegraph"),
    at: datetime | None = Query(default=None),
    db: Session = Depends(get_db),
    _: UserRow = Depends(get_current_user),
) -> AccountDetailResponse:
    target_level = get_active_level(db, level)
    acc = db.get(AccountRow, (target_level, account_id))
    if acc is None:
        raise HTTPException(status_code=404, detail=f"Account {account_id} not found")

    balance_paise = _compute_balance(db, target_level, acc, at)

    # Latest score at or before `at`
    sc_q = (
        select(ScoreRow)
        .where(
            ScoreRow.level == target_level,
            ScoreRow.model == model,
            ScoreRow.account_id == account_id,
        )
        .order_by(desc(ScoreRow.checkpoint_ts))
    )
    if at is not None:
        sc_q = sc_q.where(ScoreRow.checkpoint_ts <= at)
    sc = db.execute(sc_q).scalars().first()

    # Case status
    case_row = db.execute(
        select(CaseRow).where(CaseRow.level == target_level, CaseRow.account_id == account_id)
    ).scalar_one_or_none()
    status = case_row.status if case_row else "NEW"

    # Explanations for latest checkpoint
    reasons: list[ReasonItem] = []
    if sc is not None:
        exp = db.get(ExplanationRow, (target_level, model, sc.checkpoint_ts, account_id))
        if exp is not None:
            for f in exp.factors or []:
                reasons.append(
                    ReasonItem(
                        text=exp.text,
                        feature=str(f.get("feature", "")),
                        value=f.get("value", 0),
                        shap=float(f.get("shap", 0.0)),
                    )
                )

    # Recent payments
    pay_q = (
        select(PaymentRow)
        .where(
            PaymentRow.level == target_level,
            or_(PaymentRow.src_account == account_id, PaymentRow.dst_account == account_id),
        )
        .order_by(desc(PaymentRow.ts), desc(PaymentRow.txn_id))
        .limit(30)
    )
    if at is not None:
        pay_q = pay_q.where(PaymentRow.ts <= at)
    recent = db.execute(pay_q).scalars().all()
    recent_items = [
        RecentPaymentItem(
            txn_id=p.txn_id,
            ts=p.ts,
            direction="out" if p.src_account == account_id else "in",
            counterparty=p.dst_account if p.src_account == account_id else p.src_account,
            amount_paise=p.amount_paise,
            channel=p.channel,
        )
        for p in recent
    ]

    return AccountDetailResponse(
        account_id=acc.account_id,
        bank=acc.bank_id,
        persona=acc.persona,
        opened_at=acc.opened_at,
        balance_paise=balance_paise,
        score=float(sc.score) if sc is not None else None,
        status=status,
        reasons=reasons,
        recent_payments=recent_items,
    )


@router.get("/accounts/{account_id}/graph", response_model=AccountGraphResponse)
def get_account_graph(
    account_id: str,
    hops: int = Query(default=2, ge=1, le=3),
    level: int | None = Query(default=None),
    model: str = Query(default="mulegraph"),
    at: datetime | None = Query(default=None),
    max_nodes: int = Query(default=200, ge=10, le=300),
    db: Session = Depends(get_db),
    _: UserRow = Depends(get_current_user),
) -> AccountGraphResponse:
    target_level = get_active_level(db, level)
    if db.get(AccountRow, (target_level, account_id)) is None:
        raise HTTPException(status_code=404, detail=f"Account {account_id} not found")

    visited: set[str] = {account_id}
    frontier: set[str] = {account_id}
    edge_agg: dict[tuple[str, str], list] = defaultdict(lambda: [0, 0, None])

    for _ in range(hops):
        if not frontier or len(visited) >= max_nodes:
            break
        q = select(PaymentRow).where(
            PaymentRow.level == target_level,
            or_(PaymentRow.src_account.in_(frontier), PaymentRow.dst_account.in_(frontier)),
        )
        if at is not None:
            q = q.where(PaymentRow.ts <= at)
        q = q.order_by(desc(PaymentRow.amount_paise)).limit(1000)
        rows = db.execute(q).scalars().all()
        next_frontier: set[str] = set()
        for p in rows:
            for node in (p.src_account, p.dst_account):
                if node not in visited and len(visited) < max_nodes:
                    visited.add(node)
                    next_frontier.add(node)
            if p.src_account in visited and p.dst_account in visited:
                key = (p.src_account, p.dst_account)
                agg = edge_agg[key]
                agg[0] += 1
                agg[1] += int(p.amount_paise)
                if agg[2] is None or p.ts > agg[2]:
                    agg[2] = p.ts
        frontier = next_frontier

    accs = (
        db.execute(
            select(AccountRow).where(
                AccountRow.level == target_level, AccountRow.account_id.in_(visited)
            )
        )
        .scalars()
        .all()
    )
    acc_map = {a.account_id: a for a in accs}

    cases = (
        db.execute(
            select(CaseRow).where(CaseRow.level == target_level, CaseRow.account_id.in_(visited))
        )
        .scalars()
        .all()
    )
    status_map = {c.account_id: c.status for c in cases}

    # Latest score per node
    scores = db.execute(
        select(ScoreRow.account_id, func.max(ScoreRow.score))
        .where(
            ScoreRow.level == target_level,
            ScoreRow.model == model,
            ScoreRow.account_id.in_(visited),
        )
        .group_by(ScoreRow.account_id)
    ).all()
    score_map = {aid: float(s) for aid, s in scores}

    nodes = [
        GraphNode(
            id=nid,
            bank=acc_map[nid].bank_id if nid in acc_map else "A",
            score=score_map.get(nid),
            status=status_map.get(nid, "NEW"),
            center=(nid == account_id),
        )
        for nid in sorted(visited)
    ]
    edges = [
        GraphEdge(src=src, dst=dst, count=val[0], amount_paise=val[1], last_ts=val[2])
        for (src, dst), val in edge_agg.items()
    ]
    return AccountGraphResponse(nodes=nodes, edges=edges)


@router.get("/payments", response_model=PaymentsListResponse)
def list_payments(
    level: int | None = Query(default=None),
    account_id: str | None = Query(default=None),
    channel: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _: UserRow = Depends(get_current_user),
) -> PaymentsListResponse:
    target_level = get_active_level(db, level)
    base = select(PaymentRow).where(PaymentRow.level == target_level)
    cnt = select(func.count()).select_from(PaymentRow).where(PaymentRow.level == target_level)
    if account_id:
        cond = or_(PaymentRow.src_account == account_id, PaymentRow.dst_account == account_id)
        base = base.where(cond)
        cnt = cnt.where(cond)
    if channel:
        base = base.where(PaymentRow.channel == channel)
        cnt = cnt.where(PaymentRow.channel == channel)

    total = int(db.execute(cnt).scalar_one())
    rows = (
        db.execute(
            base.order_by(desc(PaymentRow.ts), desc(PaymentRow.txn_id)).offset(offset).limit(limit)
        )
        .scalars()
        .all()
    )
    return PaymentsListResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[
            PaymentListItem(
                txn_id=p.txn_id,
                ts=p.ts,
                src_account=p.src_account,
                dst_account=p.dst_account,
                amount_paise=p.amount_paise,
                channel=p.channel,
                src_bank=p.src_bank,
                dst_bank=p.dst_bank,
            )
            for p in rows
        ],
    )
