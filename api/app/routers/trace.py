"""Trace endpoints: POST /trace and GET /trace/{trace_id}/export (#64 / #103)."""

from __future__ import annotations

import csv
import io
from collections import OrderedDict, defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from threading import Lock
from typing import Annotated, Literal

import jinja2
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from api.app.auth import get_current_user
from api.app.db import get_db
from api.app.models import (
    AccountRow,
    ComplaintRow,
    DatasetRow,
    PaymentRow,
    ScoreRow,
    UserRow,
)
from mulegraph.trace import Complaint, trace

router = APIRouter(tags=["trace"])

MAX_CACHED_TRACES = 128
_TEMPLATE_DIR = Path(__file__).resolve().parents[1] / "templates"
_TEMPLATE_ENV = jinja2.Environment(
    loader=jinja2.FileSystemLoader(_TEMPLATE_DIR),
    autoescape=jinja2.select_autoescape(["html"]),
)


@dataclass(frozen=True)
class _CachedTrace:
    response: TraceResponse
    complaint_id: str
    victim_account: str
    rule: str


_TRACE_CACHE: OrderedDict[tuple[int, str], _CachedTrace] = OrderedDict()
_CACHE_LOCK = Lock()


class TraceRequest(BaseModel):
    complaint_id: str
    rule: Literal["fifo", "proportional"] = "fifo"


class TraceNodeItem(BaseModel):
    id: str
    label: str
    hop: int


class TraceLinkItem(BaseModel):
    source: str
    target: str
    amount_paise: int


class FreezeListItem(BaseModel):
    account_id: str
    bank: str
    tainted_held_paise: int
    recoverable_paise: int


class TraceResponse(BaseModel):
    trace_id: str
    as_of: datetime
    stolen_paise: int
    lost_to_cashout_paise: int
    untraced_paise: int
    nodes: list[TraceNodeItem]
    links: list[TraceLinkItem]
    freeze_list: list[FreezeListItem]


def _node_label(account_id: str, bank: str, persona: str) -> str:
    if account_id.startswith("CASH_"):
        return f"ATM cash-out (Bank {bank})"
    if persona == "merchant":
        return f"Shop {account_id} (Bank {bank})"
    return f"{account_id} (Bank {bank})"


def _fallback_bank(account_id: str) -> str:
    if account_id.startswith("CASH_") and len(account_id) == 6:
        return account_id[-1]
    return ""


def _cache_trace(level: int, item: _CachedTrace) -> None:
    key = (level, item.response.trace_id)
    with _CACHE_LOCK:
        _TRACE_CACHE[key] = item
        _TRACE_CACHE.move_to_end(key)
        while len(_TRACE_CACHE) > MAX_CACHED_TRACES:
            _TRACE_CACHE.popitem(last=False)


def _get_cached_trace(level: int, trace_id: str) -> _CachedTrace | None:
    key = (level, trace_id)
    with _CACHE_LOCK:
        item = _TRACE_CACHE.get(key)
        if item is not None:
            _TRACE_CACHE.move_to_end(key)
        return item


def _load_trace_inputs(
    db: Session,
    level: int,
    payment_ts: datetime,
    reported_at: datetime,
) -> tuple[pd.DataFrame, pd.Series, pd.Series, dict[str, tuple[str, str]]]:
    dst_acc = aliased(AccountRow)
    event_rows = db.execute(
        select(
            PaymentRow.txn_id,
            PaymentRow.ts,
            PaymentRow.src_account,
            PaymentRow.dst_account,
            PaymentRow.amount_paise,
            PaymentRow.channel,
            dst_acc.bank_id,
        )
        .outerjoin(
            dst_acc,
            (dst_acc.level == level) & (dst_acc.account_id == PaymentRow.dst_account),
        )
        .where(
            PaymentRow.level == level,
            PaymentRow.ts >= payment_ts,
            PaymentRow.ts <= reported_at,
        )
        .order_by(PaymentRow.ts.asc(), PaymentRow.txn_id.asc())
    ).all()

    if event_rows:
        events_df = pd.DataFrame.from_records(
            event_rows,
            columns=[
                "txn_id",
                "ts",
                "src_account",
                "dst_account",
                "amount_paise",
                "channel",
                "dst_bank",
            ],
        )
        events_df["txn_id"] = events_df["txn_id"].astype("int64")
        events_df["amount_paise"] = events_df["amount_paise"].astype("int64")
        events_df["ts"] = pd.to_datetime(events_df["ts"])
        missing_bank = events_df["dst_bank"].isna()
        if missing_bank.any():
            events_df.loc[missing_bank, "dst_bank"] = events_df.loc[
                missing_bank, "dst_account"
            ].map(_fallback_bank)
    else:
        events_df = pd.DataFrame(
            columns=[
                "txn_id",
                "ts",
                "src_account",
                "dst_account",
                "amount_paise",
                "channel",
                "dst_bank",
            ]
        )

    acc_rows = db.execute(
        select(
            AccountRow.account_id,
            AccountRow.bank_id,
            AccountRow.persona,
            AccountRow.initial_balance_paise,
        ).where(AccountRow.level == level)
    ).all()
    meta_by_id: dict[str, tuple[str, str]] = {}
    base_balances: dict[str, int] = {}
    for aid, bank_id, persona, init_bal in acc_rows:
        meta_by_id[aid] = (bank_id, persona)
        base_balances[aid] = int(init_bal)

    inflows = dict(
        db.execute(
            select(PaymentRow.dst_account, func.sum(PaymentRow.amount_paise))
            .where(PaymentRow.level == level, PaymentRow.ts <= reported_at)
            .group_by(PaymentRow.dst_account)
        ).all()
    )
    outflows = dict(
        db.execute(
            select(PaymentRow.src_account, func.sum(PaymentRow.amount_paise))
            .where(PaymentRow.level == level, PaymentRow.ts <= reported_at)
            .group_by(PaymentRow.src_account)
        ).all()
    )

    touched = set(events_df["src_account"]).union(events_df["dst_account"])
    balances = pd.Series(
        {
            aid: base_balances.get(aid, 0) + int(inflows.get(aid, 0)) - int(outflows.get(aid, 0))
            for aid in touched
        },
        dtype="int64",
    )

    latest_cp = db.scalar(
        select(func.max(ScoreRow.checkpoint_ts)).where(
            ScoreRow.level == level,
            ScoreRow.model == "mulegraph",
            ScoreRow.checkpoint_ts <= reported_at,
        )
    )
    if latest_cp is not None:
        score_rows = db.execute(
            select(ScoreRow.account_id, ScoreRow.score).where(
                ScoreRow.level == level,
                ScoreRow.model == "mulegraph",
                ScoreRow.checkpoint_ts == latest_cp,
            )
        ).all()
        scores_series = pd.Series(
            {aid: float(val) for aid, val in score_rows},
            dtype="float64",
        )
    else:
        scores_series = pd.Series(dtype="float64")
    return events_df, balances, scores_series, meta_by_id


@router.post("/trace", response_model=TraceResponse)
def run_trace(
    body: TraceRequest,
    _user: Annotated[UserRow, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> TraceResponse:
    dataset = db.scalar(select(DatasetRow).where(DatasetRow.active.is_(True)))
    if dataset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active dataset loaded",
        )

    complaint_row = db.scalar(
        select(ComplaintRow).where(
            ComplaintRow.level == dataset.level,
            ComplaintRow.complaint_id == body.complaint_id,
        )
    )
    if complaint_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Complaint {body.complaint_id!r} not found",
        )

    payment_row = db.scalar(
        select(PaymentRow).where(
            PaymentRow.level == dataset.level,
            PaymentRow.txn_id == complaint_row.txn_id,
        )
    )
    if payment_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Reported payment {complaint_row.txn_id} not found",
        )

    events_df, balances, scores_series, meta_by_id = _load_trace_inputs(
        db,
        dataset.level,
        payment_row.ts,
        complaint_row.reported_at,
    )
    complaint = Complaint(
        dst_account=payment_row.dst_account,
        ts=pd.Timestamp(payment_row.ts),
        amount=int(complaint_row.amount_paise),
        reported_at=pd.Timestamp(complaint_row.reported_at),
    )
    try:
        result = trace(
            complaint,
            events_df,
            balances,
            scores=scores_series,
            rule=body.rule,
        )
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(err),
        ) from err

    victim_id = complaint_row.victim_account
    first_mule_id = payment_row.dst_account
    node_hops: dict[str, int] = {victim_id: 0, first_mule_id: 1}
    link_totals: dict[tuple[str, str], int] = defaultdict(int)
    link_totals[(victim_id, first_mule_id)] += int(complaint_row.amount_paise)

    for edge in result.edges.itertuples(index=False):
        shifted_hop = int(edge.hop) + 1
        src = str(edge.src)
        dst = str(edge.dst)
        if dst not in node_hops or shifted_hop < node_hops[dst]:
            node_hops[dst] = shifted_hop
        if src not in node_hops:
            node_hops[src] = max(1, shifted_hop - 1)
        link_totals[(src, dst)] += int(edge.tainted)

    nodes = [
        TraceNodeItem(
            id=aid,
            label=_node_label(
                aid,
                meta_by_id[aid][0] if aid in meta_by_id else _fallback_bank(aid),
                meta_by_id[aid][1]
                if aid in meta_by_id
                else ("cash_sink" if aid.startswith("CASH_") else ""),
            ),
            hop=hop,
        )
        for aid, hop in sorted(node_hops.items(), key=lambda item: (item[1], item[0]))
    ]
    links = [
        TraceLinkItem(source=src, target=dst, amount_paise=amt)
        for (src, dst), amt in link_totals.items()
    ]
    freeze_list = [
        FreezeListItem(
            account_id=str(row.account_id),
            bank=str(row.bank_id),
            tainted_held_paise=int(row.tainted_held),
            recoverable_paise=int(row.recoverable),
        )
        for row in result.freeze_list.itertuples(index=False)
    ]

    response = TraceResponse(
        trace_id=f"TRC-{complaint_row.complaint_id}-{body.rule.upper()}",
        as_of=complaint_row.reported_at,
        stolen_paise=int(complaint_row.amount_paise),
        lost_to_cashout_paise=int(result.lost_to_cashout),
        untraced_paise=int(result.untraced),
        nodes=nodes,
        links=links,
        freeze_list=freeze_list,
    )
    _cache_trace(
        dataset.level,
        _CachedTrace(
            response=response,
            complaint_id=complaint_row.complaint_id,
            victim_account=complaint_row.victim_account,
            rule=body.rule,
        ),
    )
    return response


def _render_freeze_pdf(cached: _CachedTrace, investigator_name: str) -> bytes:
    template = _TEMPLATE_ENV.get_template("freeze_request.html")
    payload = cached.response.model_dump()
    payload.update(
        {
            "as_of": cached.response.as_of.isoformat(),
            "complaint_id": cached.complaint_id,
            "victim_account": cached.victim_account,
            "rule": cached.rule,
            "investigator_name": investigator_name,
        }
    )
    html = template.render(**payload)
    from weasyprint import HTML

    return HTML(string=html).write_pdf()


@router.get("/trace/{trace_id}/export")
def export_trace(
    trace_id: str,
    user: Annotated[UserRow, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    format: Annotated[str, Query()] = "csv",
) -> Response:
    fmt = format.lower()
    if fmt not in {"csv", "pdf"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported export format {format!r}; expected 'csv' or 'pdf'",
        )
    dataset = db.scalar(select(DatasetRow).where(DatasetRow.active.is_(True)))
    if dataset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active dataset loaded",
        )
    cached = _get_cached_trace(dataset.level, trace_id)
    if cached is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Trace {trace_id!r} not found",
        )

    if fmt == "pdf":
        pdf_bytes = _render_freeze_pdf(cached, user.name)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{trace_id}.pdf"'},
        )

    buf = io.StringIO()
    writer = csv.DictWriter(
        buf,
        fieldnames=["account_id", "bank", "tainted_held_paise", "recoverable_paise"],
        lineterminator="\n",
    )
    writer.writeheader()
    for row in cached.response.freeze_list:
        writer.writerow(row.model_dump())

    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{trace_id}.csv"'},
    )
