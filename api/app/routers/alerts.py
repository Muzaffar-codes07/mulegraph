"""Alert queue endpoint: GET /alerts (#116 / #103)."""

from __future__ import annotations

from typing import Annotated

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.app.auth import get_current_user
from api.app.db import get_db
from api.app.models import AccountRow, CaseRow, DatasetRow, ExplanationRow, ScoreRow, UserRow
from api.app.schemas import AlertItem, AlertsResponse
from mulegraph.days import N_DAYS, day_bounds
from mulegraph.io import MODELS
from mulegraph.queue import alerted_before, queue_at

router = APIRouter(tags=["alerts"])

DEFAULT_BUDGET = 50
CLOSED_STATUSES = ("FROZEN", "FALSE")


def _dataset_n_days(dataset: DatasetRow) -> int:
    if dataset.start_ts and dataset.end_ts:
        return (pd.Timestamp(dataset.end_ts) - pd.Timestamp(dataset.start_ts)).days
    return N_DAYS


def _resolve_checkpoint(day: int, at: str | None, n_days: int) -> tuple[pd.Timestamp, pd.Timestamp]:
    try:
        day_start, day_end = day_bounds(day, n_days)
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err

    if at is None or not at.strip():
        return day_start, day_end

    try:
        checkpoint = pd.Timestamp(at)
    except (TypeError, ValueError) as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid timestamp {at!r}",
        ) from err
    if pd.isna(checkpoint) or checkpoint.tzinfo is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid simulated timestamp {at!r}",
        )
    if not (day_start < checkpoint <= day_end):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Timestamp {at!r} is outside day {day} ({day_start} < at <= {day_end})",
        )
    return day_start, checkpoint


@router.get("/alerts", response_model=AlertsResponse)
def get_alerts(
    _user: Annotated[UserRow, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    day: Annotated[int, Query()] = 34,
    model: Annotated[str, Query()] = "mulegraph",
    at: Annotated[str | None, Query()] = None,
) -> AlertsResponse:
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

    n_days = _dataset_n_days(dataset)
    day_start, checkpoint = _resolve_checkpoint(day, at, n_days)
    checkpoint_dt = checkpoint.to_pydatetime()
    day_start_dt = day_start.to_pydatetime()

    score_rows = db.execute(
        select(ScoreRow.checkpoint_ts, ScoreRow.account_id, ScoreRow.score).where(
            ScoreRow.level == dataset.level,
            ScoreRow.model == model,
            ScoreRow.checkpoint_ts <= checkpoint_dt,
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

    # Decision on #116: alerted_before takes no closed list; closed holds only cases closed
    # before the requested day began.
    already_alerted = alerted_before(checkpoint, scores_df, budget=DEFAULT_BUDGET)
    closed_before = set(
        db.scalars(
            select(CaseRow.account_id).where(
                CaseRow.level == dataset.level,
                CaseRow.status.in_(CLOSED_STATUSES),
                CaseRow.updated_at <= day_start_dt,
            )
        ).all()
    )
    queued = queue_at(
        checkpoint,
        scores_df,
        already_alerted=already_alerted,
        closed=closed_before,
        budget=DEFAULT_BUDGET,
    )

    if queued.empty:
        return AlertsResponse(day=day, at=checkpoint_dt, items=[])

    queued_ids = list(queued.index)
    accounts = {
        row.account_id: row
        for row in db.scalars(
            select(AccountRow).where(
                AccountRow.level == dataset.level,
                AccountRow.account_id.in_(queued_ids),
            )
        ).all()
    }
    statuses = dict(
        db.execute(
            select(CaseRow.account_id, CaseRow.status).where(
                CaseRow.level == dataset.level,
                CaseRow.account_id.in_(queued_ids),
            )
        ).all()
    )

    reasons: dict[str, str] = {}
    exp_rows = db.execute(
        select(ExplanationRow.account_id, ExplanationRow.text)
        .where(
            ExplanationRow.level == dataset.level,
            ExplanationRow.model == model,
            ExplanationRow.account_id.in_(queued_ids),
            ExplanationRow.checkpoint_ts <= checkpoint_dt,
        )
        .order_by(ExplanationRow.checkpoint_ts.desc())
    ).all()
    for account_id, text in exp_rows:
        reasons.setdefault(account_id, text)

    items = [
        AlertItem(
            rank=rank,
            account_id=account_id,
            bank=accounts[account_id].bank_id if account_id in accounts else "",
            persona=accounts[account_id].persona if account_id in accounts else "",
            score=float(score),
            status=statuses.get(account_id, "NEW"),
            top_reason=reasons.get(account_id, ""),
        )
        for rank, (account_id, score) in enumerate(queued.items(), start=1)
    ]
    return AlertsResponse(day=day, at=checkpoint_dt, items=items)
