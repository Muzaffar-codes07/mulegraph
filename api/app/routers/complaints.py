"""Complaints endpoint: GET /complaints?before= (#120 / #103)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.app.auth import get_current_user
from api.app.db import get_db
from api.app.models import ComplaintRow, DatasetRow, UserRow

router = APIRouter(tags=["complaints"])


class ComplaintItem(BaseModel):
    complaint_id: str
    victim_account: str
    amount_paise: int
    reported_at: datetime


def _parse_before(before: str | None) -> datetime | None:
    if before is None or not before.strip():
        return None
    try:
        dt = datetime.fromisoformat(before.strip())
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid timestamp {before!r}",
        ) from err
    if dt.tzinfo is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid simulated timestamp {before!r}",
        )
    return dt


@router.get("/complaints", response_model=list[ComplaintItem])
def get_complaints(
    _user: Annotated[UserRow, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    before: Annotated[str | None, Query()] = None,
) -> list[ComplaintItem]:
    before_dt = _parse_before(before)
    dataset = db.scalar(select(DatasetRow).where(DatasetRow.active.is_(True)))
    if dataset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active dataset loaded",
        )

    stmt = select(ComplaintRow).where(ComplaintRow.level == dataset.level)
    if before_dt is not None:
        stmt = stmt.where(ComplaintRow.reported_at <= before_dt)
    rows = db.scalars(
        stmt.order_by(ComplaintRow.reported_at.desc(), ComplaintRow.complaint_id.desc())
    ).all()

    return [
        ComplaintItem(
            complaint_id=row.complaint_id,
            victim_account=row.victim_account,
            amount_paise=int(row.amount_paise),
            reported_at=row.reported_at,
        )
        for row in rows
    ]
