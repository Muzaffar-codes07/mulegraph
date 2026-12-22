"""Replay WebSocket endpoint streaming stored payments and running top-50 queue updates."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from api.app.auth import decode_token
from api.app.db import SessionLocal
from api.app.models import DatasetRow, PaymentRow, UserRow
from api.app.routers.alerts import compute_queue_items

router = APIRouter(tags=["replay"])


def _fetch_replay_context(
    level: int | None, day: int
) -> tuple[int, datetime, list[PaymentRow]] | None:
    with SessionLocal() as db:
        if level is None:
            ds = db.execute(
                select(DatasetRow).where(DatasetRow.active.is_(True))
            ).scalar_one_or_none()
            if ds is None:
                ds = db.execute(select(DatasetRow).order_by(DatasetRow.level)).scalars().first()
        else:
            ds = db.get(DatasetRow, level)

        if ds is None:
            return None

        target_level = ds.level
        start_dt = datetime.fromisoformat(ds.start_ts) + timedelta(days=day)
        end_dt = start_dt + timedelta(days=1)
        payments = (
            db.execute(
                select(PaymentRow)
                .where(
                    PaymentRow.level == target_level,
                    PaymentRow.ts >= start_dt,
                    PaymentRow.ts < end_dt,
                )
                .order_by(PaymentRow.ts, PaymentRow.txn_id)
            )
            .scalars()
            .all()
        )
        return target_level, start_dt, list(payments)


def _compute_queue_sync(
    target_level: int, day: int, model: str, h_end: datetime
) -> tuple[datetime, list]:
    with SessionLocal() as db:
        return compute_queue_items(db, target_level, day, model=model, at=h_end, budget=50)


def _authenticate_ws(token: str | None) -> bool:
    if not token:
        return False
    try:
        payload = decode_token(token)
        user_id = int(payload["sub"])
    except Exception:
        return False
    with SessionLocal() as db:
        return db.get(UserRow, user_id) is not None


@router.websocket("/ws/replay")
async def replay_ws(
    ws: WebSocket,
    day: int = Query(default=0, ge=0),
    speed: float = Query(default=5.0, gt=0.0, le=60.0),
    model: str = Query(default="mulegraph"),
    level: int | None = Query(default=None),
    token: str | None = Query(default=None),
) -> None:
    """Stream one simulated day over WebSocket with pause/resume/speed controls.

    Requires a valid JWT in ``?token=`` (note: query-string tokens may appear in
    proxy/access logs; a short-lived REST-issued WS ticket can replace this in prod).
    Never reads or sends ground truth. Truth is revealed only via admin endpoint
    GET /replay/{day}/reveal after the client receives {"type": "end"}.
    """
    if not await run_in_threadpool(_authenticate_ws, token):
        await ws.close(code=1008)
        return

    await ws.accept()

    paused = False
    stopped = False
    current_speed = float(speed)

    async def read_controls() -> None:
        nonlocal paused, stopped, current_speed
        try:
            while not stopped:
                msg = await ws.receive_json()
                mtype = msg.get("type")
                if mtype == "pause":
                    paused = True
                elif mtype == "resume":
                    paused = False
                elif mtype == "stop":
                    stopped = True
                elif mtype == "speed":
                    val = float(msg.get("value", current_speed))
                    if 0.05 <= val <= 60.0:
                        current_speed = val
        except Exception:
            stopped = True

    control_task = asyncio.create_task(read_controls())

    try:
        ctx = await run_in_threadpool(_fetch_replay_context, level, day)
        if ctx is None:
            await ws.send_json({"type": "error", "detail": "No dataset loaded"})
            await ws.send_json({"type": "end"})
            return

        target_level, start_dt, payments = ctx
        p_idx = 0
        n_pay = len(payments)
        queued_accounts: set[str] = set()

        for hour in range(24):
            if stopped:
                break
            while paused and not stopped:
                await asyncio.sleep(0.05)
            if stopped:
                break

            h_start = start_dt + timedelta(hours=hour)
            h_end = h_start + timedelta(hours=1)
            await ws.send_json({"type": "clock", "at": h_start.isoformat()})

            # Collect payments in this hour, capped at 30 emitted events/hour for smooth ticker
            hour_payments: list[PaymentRow] = []
            while p_idx < n_pay and payments[p_idx].ts < h_end:
                hour_payments.append(payments[p_idx])
                p_idx += 1

            if hour_payments:
                step = max(1, len(hour_payments) // 30)
                emitted = hour_payments[::step][:30]
                per_msg_sleep = min(0.08, (current_speed * 0.6) / max(1, len(emitted)))
                for p in emitted:
                    while paused and not stopped:
                        await asyncio.sleep(0.05)
                    if stopped:
                        break
                    touches = (p.src_account in queued_accounts) or (
                        p.dst_account in queued_accounts
                    )
                    await ws.send_json(
                        {
                            "type": "payment",
                            "ts": p.ts.isoformat(),
                            "txn_id": int(p.txn_id),
                            "src": p.src_account,
                            "dst": p.dst_account,
                            "amount_paise": int(p.amount_paise),
                            "touches_queue": touches,
                        }
                    )
                    if per_msg_sleep > 0:
                        await asyncio.sleep(per_msg_sleep)

            # Emit hourly queue update without blocking the event loop
            try:
                cutoff, items = await run_in_threadpool(
                    _compute_queue_sync, target_level, day, model, h_end
                )
            except HTTPException as exc:
                await ws.send_json({"type": "error", "detail": exc.detail})
                break
            queued_accounts = {it.account_id for it in items}
            await ws.send_json(
                {
                    "type": "queue",
                    "at": cutoff.isoformat(),
                    "items": [
                        {
                            "rank": it.rank,
                            "account_id": it.account_id,
                            "score": it.score,
                            "top_reason": it.top_reason,
                        }
                        for it in items
                    ],
                }
            )

        await ws.send_json({"type": "end"})
    except WebSocketDisconnect:
        pass
    finally:
        stopped = True
        control_task.cancel()
