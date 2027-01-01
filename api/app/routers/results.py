"""Results and admin replay-reveal endpoints (#121 / #103).

This is the only API router permitted to read ground-truth tables.
"""

from __future__ import annotations

from typing import Annotated, Any

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.app.auth import get_current_user, require_admin
from api.app.db import get_db
from api.app.models import AccountTruthRow, DatasetRow, ResultRow, UserRow
from mulegraph.days import N_DAYS, day_bounds
from mulegraph.eval.labels import MULE_ROLES

router = APIRouter(tags=["results"])


class RevealResponse(BaseModel):
    mules: list[str]


def _dataset_n_days(dataset: DatasetRow) -> int:
    if dataset.start_ts and dataset.end_ts:
        return (pd.Timestamp(dataset.end_ts) - pd.Timestamp(dataset.start_ts)).days
    return N_DAYS


@router.get("/results")
def get_results(
    _user: Annotated[UserRow, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, dict[str, Any]]:
    rows = db.scalars(select(ResultRow).order_by(ResultRow.exp_id.asc())).all()
    return {row.exp_id: dict(row.body) for row in rows}


@router.get("/replay/{day}/reveal", response_model=RevealResponse)
def reveal_day_mules(
    day: int,
    _admin: Annotated[UserRow, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> RevealResponse:
    dataset = db.scalar(select(DatasetRow).where(DatasetRow.active.is_(True)))
    if dataset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active dataset loaded",
        )

    n_days = _dataset_n_days(dataset)
    try:
        _, day_end = day_bounds(day, n_days)
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err

    day_end_dt = day_end.to_pydatetime()
    mules = list(
        db.scalars(
            select(AccountTruthRow.account_id)
            .where(
                AccountTruthRow.level == dataset.level,
                AccountTruthRow.role.in_(MULE_ROLES),
                AccountTruthRow.recruited_at.is_not(None),
                AccountTruthRow.recruited_at <= day_end_dt,
            )
            .order_by(AccountTruthRow.account_id.asc())
        ).all()
    )
    return RevealResponse(mules=mules)
