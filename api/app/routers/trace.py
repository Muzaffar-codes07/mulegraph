"""Trace API integration calling Muzaffar's mulegraph.trace.trace().

Returns 501 until mulegraph.trace.trace is implemented.
"""

from __future__ import annotations

import csv
import io as stdlib_io
import uuid
from collections import OrderedDict, defaultdict
from datetime import timedelta
from types import SimpleNamespace

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.app.auth import get_current_user
from api.app.db import get_db
from api.app.models import AccountRow, ComplaintRow, PaymentRow, UserRow
from api.app.routers.datasets import get_active_level
from api.app.schemas import (
    FreezeListRow,
    TraceLink,
    TraceNode,
    TraceRequest,
    TraceResponse,
)

router = APIRouter(prefix="/trace", tags=["trace"])

# Bounded in-memory cache of recent trace responses for CSV/PDF export in the demo
_MAX_TRACE_CACHE = 128
_TRACE_CACHE: OrderedDict[str, TraceResponse] = OrderedDict()


@router.post("", response_model=TraceResponse)
def trace_complaint(
    body: TraceRequest,
    level: int | None = Query(default=None),
    db: Session = Depends(get_db),
    _: UserRow = Depends(get_current_user),
) -> TraceResponse:
    target_level = get_active_level(db, level)
    comp = db.get(ComplaintRow, (target_level, body.complaint_id))
    if comp is None:
        raise HTTPException(status_code=404, detail=f"Complaint {body.complaint_id} not found")

    src_txn = db.get(PaymentRow, (target_level, comp.txn_id))
    if src_txn is None:
        raise HTTPException(status_code=404, detail=f"Source transaction {comp.txn_id} not found")

    as_of = comp.reported_at
    window = timedelta(days=body.window_days)
    trace_cutoff = min(as_of, src_txn.ts + window)

    acc_rows = db.execute(
        select(AccountRow.account_id, AccountRow.bank_id, AccountRow.initial_balance_paise).where(
            AccountRow.level == target_level
        )
    ).all()
    bank_map = {a.account_id: a.bank_id for a in acc_rows}
    balances = {a.account_id: int(a.initial_balance_paise) for a in acc_rows}

    # Aggregate inflows/outflows up to as_of in SQL (avoids loading 1M+ rows into Python)
    in_sums = db.execute(
        select(PaymentRow.dst_account, func.sum(PaymentRow.amount_paise))
        .where(PaymentRow.level == target_level, PaymentRow.ts <= as_of)
        .group_by(PaymentRow.dst_account)
    ).all()
    for acc_id, tot in in_sums:
        balances[acc_id] = balances.get(acc_id, 0) + int(tot)

    out_sums = db.execute(
        select(PaymentRow.src_account, func.sum(PaymentRow.amount_paise))
        .where(PaymentRow.level == target_level, PaymentRow.ts <= as_of)
        .group_by(PaymentRow.src_account)
    ).all()
    for acc_id, tot in out_sums:
        balances[acc_id] = balances.get(acc_id, 0) - int(tot)

    import mulegraph.trace as trace_mod

    engine_trace = getattr(trace_mod, "trace", None)
    if engine_trace is None:
        raise HTTPException(
            status_code=501,
            detail="mulegraph.trace.trace is not implemented yet",
        )

    trace_id = str(uuid.uuid4())[:8]

    pay_tuples = db.execute(
        select(
            PaymentRow.txn_id,
            PaymentRow.ts,
            PaymentRow.src_account,
            PaymentRow.dst_account,
            PaymentRow.amount_paise,
            PaymentRow.channel,
            PaymentRow.src_bank,
            PaymentRow.dst_bank,
        )
        .where(
            PaymentRow.level == target_level,
            PaymentRow.ts > src_txn.ts,
            PaymentRow.ts <= trace_cutoff,
        )
        .order_by(PaymentRow.ts, PaymentRow.txn_id)
    ).all()
    payments_df = pd.DataFrame(
        pay_tuples,
        columns=[
            "txn_id",
            "ts",
            "src_account",
            "dst_account",
            "amount_paise",
            "channel",
            "src_bank",
            "dst_bank",
        ],
    )

    complaint_obj = SimpleNamespace(
        complaint_id=comp.complaint_id,
        victim_account=comp.victim_account,
        txn_id=comp.txn_id,
        dst_account=src_txn.dst_account,
        ts=pd.Timestamp(src_txn.ts),
        amount=int(comp.amount_paise),
        amount_paise=int(comp.amount_paise),
        reported_at=pd.Timestamp(as_of),
    )
    res = engine_trace(
        complaint_obj,
        payments_df,
        balances,
        scores=None,
        rule=body.rule,
        max_hops=body.max_hops,
        window=window,
    )
    engine_name = "mulegraph.trace"
    node_hops: dict[str, int] = {src_txn.dst_account: 0}
    link_agg: dict[tuple[str, str], int] = defaultdict(int)
    for e in res.edges:
        node_hops.setdefault(str(e.src), max(0, int(e.hop) - 1))
        node_hops.setdefault(str(e.dst), int(e.hop))
        link_agg[(str(e.src), str(e.dst))] += int(e.tainted)
    nodes = [
        TraceNode(id=nid, label=f"{nid} ({bank_map.get(nid, '?')})", hop=hop)
        for nid, hop in sorted(node_hops.items(), key=lambda kv: (kv[1], kv[0]))
    ]
    links = [
        TraceLink(source=s, target=d, amount_paise=a) for (s, d), a in link_agg.items() if a > 0
    ]
    freeze_list = [
        FreezeListRow(
            account_id=str(f.account_id),
            bank=str(f.bank_id),
            tainted_held_paise=int(f.tainted_held),
            recoverable_paise=int(f.recoverable),
        )
        for f in res.freeze_list
    ]
    lost_to_cashout = int(res.lost_to_cashout)
    untraced = int(res.untraced)

    response = TraceResponse(
        trace_id=trace_id,
        as_of=as_of,
        rule=body.rule,
        stolen_paise=int(comp.amount_paise),
        lost_to_cashout_paise=lost_to_cashout,
        untraced_paise=untraced,
        nodes=nodes,
        links=links,
        freeze_list=freeze_list,
        engine=engine_name,
    )
    _TRACE_CACHE[trace_id] = response
    _TRACE_CACHE.move_to_end(trace_id)
    while len(_TRACE_CACHE) > _MAX_TRACE_CACHE:
        _TRACE_CACHE.popitem(last=False)
    return response


@router.get("/{trace_id}/export")
def export_trace(
    trace_id: str,
    format: str = Query(default="csv", pattern="^(csv|pdf)$"),
    _: UserRow = Depends(get_current_user),
) -> Response:
    tr = _TRACE_CACHE.get(trace_id)
    if tr is None:
        raise HTTPException(status_code=404, detail=f"Trace {trace_id} not found")

    if format == "csv":
        buf = stdlib_io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["account_id", "bank", "tainted_held_paise", "recoverable_paise"])
        for row in tr.freeze_list:
            writer.writerow(
                [row.account_id, row.bank, row.tainted_held_paise, row.recoverable_paise]
            )
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="freeze_{trace_id}.csv"'},
        )

    raise HTTPException(
        status_code=501,
        detail="PDF export requires WeasyPrint with Pango (enabled in Docker API container).",
    )
