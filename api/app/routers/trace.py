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
from sqlalchemy import func, or_, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from api.app.auth import get_current_user
from api.app.db import get_db
from api.app.models import (
    AccountRow,
    ComplaintRow,
    DatasetRow,
    PaymentRow,
    UserRow,
)
from mulegraph.trace import Complaint, trace
from mulegraph.trace.fifo import MAX_HOPS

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


def _reachable(
    db: Session, level: int, first: str, start: datetime, end: datetime
) -> dict[str, datetime]:
    """The accounts money paid to `first` at `start` can get to by `end`, and how early.

    Follows payments in time order, and stops where trace() stops: at shops, at cash machines
    and after MAX_HOPS. So every account trace() can find stolen money in is among them.
    """
    earliest = {first: start}
    newest = [first]
    for _ in range(MAX_HOPS):
        rows = db.execute(
            select(PaymentRow.src_account, PaymentRow.dst_account, PaymentRow.ts).where(
                PaymentRow.level == level,
                PaymentRow.src_account.in_(newest),
                PaymentRow.ts >= start,
                PaymentRow.ts <= end,
                PaymentRow.channel != "P2M",
            )
        ).all()
        found: dict[str, datetime] = {}
        for src, dst, ts in rows:
            if ts < earliest[src] or dst.startswith("CASH_"):
                continue
            if ts < min(found.get(dst, datetime.max), earliest.get(dst, datetime.max)):
                found[dst] = ts
        if not found:
            break
        earliest.update(found)
        newest = list(found)
    return earliest


def _sums(
    db: Session, level: int, side: InstrumentedAttribute[str], accounts: list[str], end: datetime
) -> dict[str, int]:
    """What each account received (side = dst_account) or sent (src_account) until `end`."""
    rows = db.execute(
        select(side, func.sum(PaymentRow.amount_paise))
        .where(PaymentRow.level == level, side.in_(accounts), PaymentRow.ts <= end)
        .group_by(side)
    )
    return {aid: int(total) for aid, total in rows.all()}


def _load_trace_inputs(
    db: Session, level: int, payment: PaymentRow, reported_at: datetime
) -> tuple[pd.DataFrame, pd.Series, dict[str, tuple[str, str]]]:
    """The payments and balances trace() needs, and the bank and persona of each account.

    Loads only the payments of accounts the stolen money can reach (#71).
    """
    reached = list(_reachable(db, level, payment.dst_account, payment.ts, reported_at))
    columns = ["txn_id", "ts", "src_account", "dst_account", "amount_paise", "channel"]
    events_df = pd.DataFrame.from_records(
        db.execute(
            select(*(getattr(PaymentRow, name) for name in columns)).where(
                PaymentRow.level == level,
                or_(PaymentRow.src_account.in_(reached), PaymentRow.dst_account.in_(reached)),
                PaymentRow.ts >= payment.ts,
                PaymentRow.ts <= reported_at,
            )
        ).all(),
        columns=columns,
    ).astype({"txn_id": "int64", "amount_paise": "int64"})
    events_df["ts"] = pd.to_datetime(events_df["ts"])

    touched = set(events_df["src_account"]).union(events_df["dst_account"])
    acc_rows = db.execute(
        select(
            AccountRow.account_id,
            AccountRow.bank_id,
            AccountRow.persona,
            AccountRow.initial_balance_paise,
        ).where(AccountRow.level == level, AccountRow.account_id.in_(touched))
    ).all()
    meta_by_id = {aid: (bank_id, persona) for aid, bank_id, persona, _ in acc_rows}
    initial = {aid: int(balance) for aid, _, _, balance in acc_rows}
    events_df["dst_bank"] = [
        meta_by_id[aid][0] if aid in meta_by_id else _fallback_bank(aid)
        for aid in events_df["dst_account"]
    ]

    # trace() wants a balance for everyone in the payments, but only uses those of the accounts
    # the money reaches. The others get 0, because adding up their whole history takes long.
    balances = pd.Series(0, index=sorted(touched), dtype="int64")
    received = _sums(db, level, PaymentRow.dst_account, reached, reported_at)
    sent = _sums(db, level, PaymentRow.src_account, reached, reported_at)
    for aid in touched.intersection(reached):
        balances[aid] = initial.get(aid, 0) + received.get(aid, 0) - sent.get(aid, 0)
    return events_df, balances, meta_by_id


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

    events_df, balances, meta_by_id = _load_trace_inputs(
        db, dataset.level, payment_row, complaint_row.reported_at
    )
    complaint = Complaint(
        dst_account=payment_row.dst_account,
        ts=pd.Timestamp(payment_row.ts),
        amount=int(complaint_row.amount_paise),
        reported_at=pd.Timestamp(complaint_row.reported_at),
    )
    try:
        result = trace(complaint, events_df, balances, rule=body.rule)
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
