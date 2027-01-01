"""Replay WebSocket server streaming simulated payments and hourly alert queues (#53 / #103)."""

from __future__ import annotations

import asyncio
import math
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.app.auth import decode_token
from api.app.db import get_db
from api.app.models import (
    CaseRow,
    DatasetRow,
    ExplanationRow,
    PaymentRow,
    ScoreRow,
    UserRow,
)
from mulegraph.days import N_DAYS, day_bounds
from mulegraph.io import MODELS
from mulegraph.queue import alerted_before, queue_at

router = APIRouter(tags=["replay"])

DEFAULT_BUDGET = 50
CLOSED_STATUSES = ("FROZEN", "FALSE")
MAX_PAYMENTS_PER_SEC = 30
MINUTES_PER_HOUR = 60
HOURS_PER_DAY = 24
MINUTES_PER_DAY = HOURS_PER_DAY * MINUTES_PER_HOUR


@dataclass(frozen=True)
class _ReplayPayment:
    minute_idx: int
    ts: datetime
    txn_id: int
    src: str
    dst: str
    amount_paise: int


@dataclass(frozen=True)
class _ReplayDayData:
    day_start: datetime
    payments_by_minute: list[list[_ReplayPayment]]
    hourly_queues: dict[int, list[dict[str, object]]]


def _authenticate_ws(token: str | None, db: Session) -> UserRow | None:
    if not token or not token.strip():
        return None
    try:
        payload = decode_token(token.strip())
        user_id = int(payload["sub"])
    except (HTTPException, KeyError, ValueError, TypeError):
        return None
    return db.get(UserRow, user_id)


def _dataset_n_days(dataset: DatasetRow) -> int:
    if dataset.start_ts and dataset.end_ts:
        return (pd.Timestamp(dataset.end_ts) - pd.Timestamp(dataset.start_ts)).days
    return N_DAYS


def _load_replay_day(db: Session, day: int, model: str) -> _ReplayDayData | None:
    if model not in MODELS:
        return None

    dataset = db.scalar(select(DatasetRow).where(DatasetRow.active.is_(True)))
    if dataset is None:
        return None

    n_days = _dataset_n_days(dataset)
    try:
        day_start_ts, day_end_ts = day_bounds(day, n_days)
    except ValueError:
        return None

    day_start = day_start_ts.to_pydatetime()
    day_end = day_end_ts.to_pydatetime()

    payment_rows = db.execute(
        select(
            PaymentRow.txn_id,
            PaymentRow.ts,
            PaymentRow.src_account,
            PaymentRow.dst_account,
            PaymentRow.amount_paise,
        )
        .where(
            PaymentRow.level == dataset.level,
            PaymentRow.ts > day_start,
            PaymentRow.ts <= day_end,
        )
        .order_by(PaymentRow.ts.asc(), PaymentRow.txn_id.asc())
    ).all()

    payments_by_minute: list[list[_ReplayPayment]] = [[] for _ in range(MINUTES_PER_DAY)]
    for txn_id, ts, src, dst, amount_paise in payment_rows:
        elapsed_min = int(math.ceil((ts - day_start).total_seconds() / 60.0))
        bucket = min(MINUTES_PER_DAY - 1, max(0, elapsed_min - 1))
        payments_by_minute[bucket].append(
            _ReplayPayment(
                minute_idx=bucket,
                ts=ts,
                txn_id=int(txn_id),
                src=str(src),
                dst=str(dst),
                amount_paise=int(amount_paise),
            )
        )

    score_rows = db.execute(
        select(ScoreRow.checkpoint_ts, ScoreRow.account_id, ScoreRow.score).where(
            ScoreRow.level == dataset.level,
            ScoreRow.model == model,
            ScoreRow.checkpoint_ts <= day_end,
        )
    ).all()
    if score_rows:
        scores_df = pd.DataFrame(score_rows, columns=["checkpoint_ts", "account_id", "score"])
    else:
        scores_df = pd.DataFrame(
            {
                "checkpoint_ts": pd.Series([], dtype="datetime64[us]"),
                "account_id": pd.Series([], dtype="str"),
                "score": pd.Series([], dtype="float64"),
            }
        )

    closed_before = set(
        db.scalars(
            select(CaseRow.account_id).where(
                CaseRow.level == dataset.level,
                CaseRow.status.in_(CLOSED_STATUSES),
                CaseRow.updated_at <= day_start,
            )
        ).all()
    )
    already_alerted = alerted_before(day_end_ts, scores_df, budget=DEFAULT_BUDGET)

    exp_rows = db.execute(
        select(ExplanationRow.account_id, ExplanationRow.checkpoint_ts, ExplanationRow.text)
        .where(
            ExplanationRow.level == dataset.level,
            ExplanationRow.model == model,
            ExplanationRow.checkpoint_ts <= day_end,
        )
        .order_by(ExplanationRow.checkpoint_ts.asc())
    ).all()
    exp_by_account: dict[str, list[tuple[datetime, str]]] = {}
    for aid, cp_ts, text in exp_rows:
        exp_by_account.setdefault(str(aid), []).append((cp_ts, str(text)))

    hourly_queues: dict[int, list[dict[str, object]]] = {}
    for hour in range(1, HOURS_PER_DAY + 1):
        hour_end_ts = day_start_ts + pd.Timedelta(hours=hour)
        hour_end_dt = hour_end_ts.to_pydatetime()
        queued = queue_at(
            hour_end_ts,
            scores_df,
            already_alerted=already_alerted,
            closed=closed_before,
            budget=DEFAULT_BUDGET,
        )
        items: list[dict[str, object]] = []
        for rank, (aid, score) in enumerate(queued.items(), start=1):
            reason = ""
            for cp_ts, text in reversed(exp_by_account.get(str(aid), ())):
                if cp_ts <= hour_end_dt:
                    reason = text
                    break
            items.append(
                {
                    "rank": rank,
                    "account_id": str(aid),
                    "score": float(score),
                    "top_reason": reason,
                }
            )
        hourly_queues[hour] = items

    return _ReplayDayData(
        day_start=day_start,
        payments_by_minute=payments_by_minute,
        hourly_queues=hourly_queues,
    )


def _sample_minute_payments(
    minute_payments: list[_ReplayPayment],
    quota: float,
    emitted_times: deque[float],
    now: float,
) -> tuple[list[_ReplayPayment], float]:
    while emitted_times and now - emitted_times[0] >= 1.0:
        emitted_times.popleft()
    window_room = max(0, MAX_PAYMENTS_PER_SEC - len(emitted_times))
    budget = min(window_room, int(quota))
    if budget <= 0 or not minute_payments:
        return [], quota
    if len(minute_payments) <= budget:
        return minute_payments, quota - len(minute_payments)
    step = len(minute_payments) / budget
    selected = [minute_payments[int(i * step)] for i in range(budget)]
    return selected, quota - len(selected)


@router.websocket("/ws/replay")
async def replay_ws(
    websocket: WebSocket,
    db: Annotated[Session, Depends(get_db)],
    day: int = Query(default=34),
    speed: float = Query(default=5.0),
    token: str | None = Query(default=None),
    model: str = Query(default="mulegraph"),
) -> None:
    """Stream simulated minutes, sampled payments, and hourly alert queues over WebSocket."""
    if _authenticate_ws(token, db) is None:
        await websocket.close(code=1008)
        return

    if not math.isfinite(speed) or speed <= 0:
        await websocket.close(code=1008)
        return

    data = await asyncio.to_thread(_load_replay_day, db, day=day, model=model)
    if data is None:
        await websocket.close(code=1008)
        return

    await websocket.accept()

    paused = False
    stopped = False
    speed_changed = False
    current_speed = float(speed)
    wake_event = asyncio.Event()

    async def read_controls() -> None:
        nonlocal paused, stopped, speed_changed, current_speed
        try:
            while not stopped:
                msg = await websocket.receive_json()
                if not isinstance(msg, dict):
                    continue
                msg_type = msg.get("type")
                if msg_type == "pause":
                    paused = True
                    wake_event.set()
                elif msg_type == "resume":
                    paused = False
                    wake_event.set()
                elif msg_type == "speed":
                    raw = msg.get("value")
                    try:
                        next_speed = float(raw)
                    except (TypeError, ValueError):
                        continue
                    if math.isfinite(next_speed) and next_speed > 0:
                        current_speed = next_speed
                        speed_changed = True
                        wake_event.set()
        except (WebSocketDisconnect, RuntimeError):
            stopped = True
            wake_event.set()
        except Exception:
            stopped = True
            wake_event.set()

    control_task = asyncio.create_task(read_controls())

    anchor_wall: float | None = None
    sim_minutes_since_anchor = 0
    quota = 1.0
    emitted_times: deque[float] = deque()
    queued_accounts: set[str] = set()

    try:
        for minute in range(1, MINUTES_PER_DAY + 1):
            while True:
                if stopped:
                    return
                if paused:
                    anchor_wall = None
                    sim_minutes_since_anchor = 0
                    wake_event.clear()
                    if paused and not stopped:
                        await wake_event.wait()
                    continue
                if anchor_wall is None or speed_changed:
                    anchor_wall = time.monotonic()
                    sim_minutes_since_anchor = 0
                    speed_changed = False
                target_wall = anchor_wall + (sim_minutes_since_anchor + 1) * (
                    current_speed / MINUTES_PER_HOUR
                )
                remaining = target_wall - time.monotonic()
                if remaining <= 0:
                    sim_minutes_since_anchor += 1
                    break
                wake_event.clear()
                if paused or stopped or speed_changed:
                    continue
                try:
                    await asyncio.wait_for(wake_event.wait(), timeout=remaining)
                except TimeoutError:
                    sim_minutes_since_anchor += 1
                    break

            if stopped:
                return

            cur_dt = data.day_start + timedelta(minutes=minute)
            await websocket.send_json({"type": "clock", "at": cur_dt.isoformat()})

            quota = min(
                float(MAX_PAYMENTS_PER_SEC),
                quota + MAX_PAYMENTS_PER_SEC * (current_speed / MINUTES_PER_HOUR),
            )
            now = time.monotonic()
            to_send, quota = _sample_minute_payments(
                data.payments_by_minute[minute - 1],
                quota,
                emitted_times,
                now,
            )
            for pay in to_send:
                if stopped:
                    return
                touches = (pay.src in queued_accounts) or (pay.dst in queued_accounts)
                await websocket.send_json(
                    {
                        "type": "payment",
                        "ts": pay.ts.isoformat(),
                        "txn_id": pay.txn_id,
                        "src": pay.src,
                        "dst": pay.dst,
                        "amount_paise": pay.amount_paise,
                        "touches_queue": touches,
                    }
                )
                emitted_times.append(time.monotonic())

            if minute % MINUTES_PER_HOUR == 0:
                hour = minute // MINUTES_PER_HOUR
                items = data.hourly_queues[hour]
                queued_accounts = {str(item["account_id"]) for item in items}
                await websocket.send_json(
                    {
                        "type": "queue",
                        "at": cur_dt.isoformat(),
                        "items": items,
                    }
                )

        if not stopped:
            await websocket.send_json({"type": "end"})
    except WebSocketDisconnect:
        pass
    finally:
        stopped = True
        wake_event.set()
        control_task.cancel()
        await asyncio.gather(control_task, return_exceptions=True)
