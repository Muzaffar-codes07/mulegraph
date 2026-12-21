"""Trace API integration calling Muzaffar's mulegraph.trace.trace().

When Muzaffar's tracing module is not yet installed, uses a clearly labelled
integration adapter implementing the exact 04 TRD / 06 Protocol contract so
frontend and API integration tests can run end to end.
"""

from __future__ import annotations

import csv
import io as stdlib_io
import uuid
from collections import OrderedDict, defaultdict, deque
from datetime import datetime, timedelta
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


def _adapter_trace(
    start_account: str,
    start_ts: datetime,
    stolen_paise: int,
    as_of: datetime,
    payments_df: pd.DataFrame,
    balances: dict[str, int],
    bank_map: dict[str, str],
    rule: str,
    max_hops: int,
    window: timedelta,
) -> tuple[list[TraceNode], list[TraceLink], list[FreezeListRow], int, int]:
    """Integration adapter used only until Muzaffar's mulegraph.trace module lands."""
    held: dict[str, int] = defaultdict(int)
    held[start_account] = stolen_paise
    node_hops: dict[str, int] = {start_account: 0}
    links: dict[tuple[str, str], int] = defaultdict(int)
    lost_to_cashout = 0

    out_by_src: dict[str, list] = defaultdict(list)
    if not payments_df.empty:
        sub = payments_df[payments_df["ts"] <= as_of].sort_values(
            ["ts", "txn_id"], kind="mergesort"
        )
        for r in sub.itertuples(index=False):
            out_by_src[str(r.src_account)].append(r)

    frontier: deque[tuple[str, datetime, int]] = deque([(start_account, start_ts, 0)])
    visited_edge: set[int] = set()

    while frontier:
        acc, since_ts, hop = frontier.popleft()
        if hop >= max_hops or held[acc] <= 0:
            continue
        cutoff = min(as_of, since_ts + window)
        for p in out_by_src.get(acc, ()):
            tid = int(p.txn_id)
            if tid in visited_edge:
                continue
            pts = p.ts.to_pydatetime() if isinstance(p.ts, pd.Timestamp) else p.ts
            if not (since_ts < pts <= cutoff):
                continue
            avail = held[acc]
            if avail <= 0:
                break
            amt = int(p.amount_paise)
            if rule == "proportional":
                bal_est = max(amt, balances.get(acc, amt))
                tainted_moved = min(avail, int(round(amt * (avail / bal_est))))
            else:
                tainted_moved = min(avail, amt)
            if tainted_moved <= 0:
                continue
            visited_edge.add(tid)
            held[acc] -= tainted_moved
            dst = str(p.dst_account)
            links[(acc, dst)] += tainted_moved
            node_hops.setdefault(dst, hop + 1)

            if dst.startswith("CASH_") or str(p.channel) == "ATM_CASHOUT":
                lost_to_cashout += tainted_moved
            else:
                held[dst] += tainted_moved
                if hop + 1 < max_hops:
                    frontier.append((dst, pts, hop + 1))

    nodes = [
        TraceNode(id=nid, label=f"{nid} ({bank_map.get(nid, '?')})", hop=hop)
        for nid, hop in sorted(node_hops.items(), key=lambda kv: (kv[1], kv[0]))
    ]
    trace_links = [
        TraceLink(source=src, target=dst, amount_paise=amt)
        for (src, dst), amt in links.items()
        if amt > 0
    ]
    freeze_list = [
        FreezeListRow(
            account_id=aid,
            bank=bank_map.get(aid, "A"),
            tainted_held_paise=amt,
            recoverable_paise=min(amt, max(0, balances.get(aid, amt))),
        )
        for aid, amt in sorted(held.items(), key=lambda kv: -kv[1])
        if amt > 0 and not aid.startswith("CASH_")
    ]
    accounted = lost_to_cashout + sum(f.tainted_held_paise for f in freeze_list)
    untraced = max(0, stolen_paise - accounted)
    return nodes, trace_links, freeze_list, lost_to_cashout, untraced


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

    trace_id = str(uuid.uuid4())[:8]
    engine_name = "integration_adapter"

    try:
        from mulegraph.trace import trace as engine_trace  # type: ignore[import-not-found]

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
    except ImportError:
        # Hop-by-hop SQL frontier query (respects as_of cutoff; avoids full-table load)
        frontier_accounts = {src_txn.dst_account}
        collected: list = []
        seen_txns: set[int] = set()
        for _ in range(body.max_hops):
            if not frontier_accounts:
                break
            hop_rows = db.execute(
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
                    PaymentRow.src_account.in_(frontier_accounts),
                    PaymentRow.ts > src_txn.ts,
                    PaymentRow.ts <= trace_cutoff,
                )
                .order_by(PaymentRow.ts, PaymentRow.txn_id)
            ).all()
            next_frontier: set[str] = set()
            for r in hop_rows:
                if r.txn_id not in seen_txns:
                    seen_txns.add(r.txn_id)
                    collected.append(r)
                    if not str(r.dst_account).startswith("CASH_"):
                        next_frontier.add(str(r.dst_account))
            frontier_accounts = next_frontier

        payments_df = pd.DataFrame(
            collected,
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
        nodes, links, freeze_list, lost_to_cashout, untraced = _adapter_trace(
            start_account=src_txn.dst_account,
            start_ts=src_txn.ts,
            stolen_paise=int(comp.amount_paise),
            as_of=as_of,
            payments_df=payments_df,
            balances=balances,
            bank_map=bank_map,
            rule=body.rule,
            max_hops=body.max_hops,
            window=window,
        )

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
