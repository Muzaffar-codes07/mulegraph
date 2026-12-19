"""Alert queue endpoint following the running top-50 rule in 04 TRD."""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from api.app.auth import get_current_user
from api.app.db import get_db
from api.app.models import AccountRow, CaseRow, DatasetRow, ExplanationRow, ScoreRow, UserRow
from api.app.routers.datasets import get_active_level
from api.app.schemas import AlertItem, AlertsResponse

router = APIRouter(prefix="/alerts", tags=["alerts"])


def compute_queue_items(
    db: Session,
    level: int,
    day: int,
    model: str = "mulegraph",
    at: datetime | None = None,
    budget: int = 50,
) -> tuple[datetime, list[AlertItem]]:
    """Compute the top-50 alert queue for a day and optional checkpoint cutoff.

    Uses Muzaffar's `mulegraph.queue.queue_at` when available; otherwise applies the
    equivalent max-score-per-account SQL filter excluding FROZEN/FALSE accounts.
    """
    ds = db.get(DatasetRow, level)
    start_dt = datetime.fromisoformat(ds.start_ts) if ds else datetime(2026, 6, 1)
    day_start = start_dt + timedelta(days=day)
    cutoff = at if at is not None else (day_start + timedelta(days=1))

    # Closed cases (FROZEN or FALSE) are excluded
    closed_rows = db.execute(
        select(CaseRow.account_id, CaseRow.status).where(CaseRow.level == level)
    ).all()
    status_map = {aid: st for aid, st in closed_rows}
    closed_set = {aid for aid, st in closed_rows if st in {"FROZEN", "FALSE"}}

    # Pull day's scores up to cutoff
    score_rows = db.execute(
        select(ScoreRow.account_id, ScoreRow.checkpoint_ts, ScoreRow.score).where(
            ScoreRow.level == level,
            ScoreRow.model == model,
            ScoreRow.checkpoint_ts > day_start,
            ScoreRow.checkpoint_ts <= cutoff,
        )
    ).all()

    if not score_rows:
        return cutoff, []

    best_rows: list[tuple[str, float]] = []
    try:
        import pandas as pd
        from mulegraph.queue import queue_at  # type: ignore[import-not-found]

        df = pd.DataFrame(score_rows, columns=["account_id", "ts", "score"])
        top_series = queue_at(
            pd.Timestamp(cutoff),
            df,
            already_alerted=set(),
            closed=closed_set,
            budget=budget,
        )
        best_rows = [(str(aid), float(sc)) for aid, sc in top_series.items()]
    except ImportError:
        # Clean fallback matching 04 TRD queue_at rule until Muzaffar pushes mulegraph/queue.py
        best_map: dict[str, float] = {}
        for aid, _ts, sc in score_rows:
            if aid in closed_set:
                continue
            val = float(sc)
            if aid not in best_map or val > best_map[aid]:
                best_map[aid] = val
        best_rows = sorted(best_map.items(), key=lambda kv: (-kv[1], kv[0]))[:budget]

    if not best_rows:
        return cutoff, []

    acc_ids = [aid for aid, _ in best_rows]
    accs = (
        db.execute(
            select(AccountRow).where(AccountRow.level == level, AccountRow.account_id.in_(acc_ids))
        )
        .scalars()
        .all()
    )
    acc_map = {a.account_id: a for a in accs}

    # Latest explanation text per account
    exps = (
        db.execute(
            select(ExplanationRow)
            .where(
                ExplanationRow.level == level,
                ExplanationRow.model == model,
                ExplanationRow.account_id.in_(acc_ids),
                ExplanationRow.checkpoint_ts <= cutoff,
            )
            .order_by(desc(ExplanationRow.checkpoint_ts))
        )
        .scalars()
        .all()
    )
    exp_map: dict[str, str] = {}
    for e in exps:
        exp_map.setdefault(e.account_id, e.text)

    items = [
        AlertItem(
            rank=idx + 1,
            account_id=aid,
            bank=acc_map[aid].bank_id if aid in acc_map else "A",
            persona=acc_map[aid].persona if aid in acc_map else "unknown",
            score=round(sc, 6),
            status=status_map.get(aid, "NEW"),
            top_reason=exp_map.get(aid, "Flagged by model score (explanation pending)"),
        )
        for idx, (aid, sc) in enumerate(best_rows)
    ]
    return cutoff, items


@router.get("", response_model=AlertsResponse)
def get_alerts(
    day: int = Query(default=0, ge=0),
    model: str = Query(default="mulegraph"),
    level: int | None = Query(default=None),
    at: datetime | None = Query(default=None),
    budget: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: UserRow = Depends(get_current_user),
) -> AlertsResponse:
    target_level = get_active_level(db, level)
    cutoff, items = compute_queue_items(db, target_level, day, model=model, at=at, budget=budget)
    return AlertsResponse(day=day, at=cutoff.isoformat(), model=model, items=items)


def latest_score_day(db: Session, level: int, model: str = "mulegraph") -> int:
    ds = db.get(DatasetRow, level)
    if ds is None:
        return 0
    max_ts = db.execute(
        select(func.max(ScoreRow.checkpoint_ts)).where(
            ScoreRow.level == level, ScoreRow.model == model
        )
    ).scalar_one_or_none()
    if max_ts is None:
        return 0
    return max(0, (max_ts - datetime.fromisoformat(ds.start_ts)).days)
