"""Complaints listing route."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from api.app.auth import get_current_user
from api.app.db import get_db
from api.app.models import ComplaintRow, UserRow
from api.app.routers.datasets import get_active_level
from api.app.schemas import ComplaintItem

router = APIRouter(prefix="/complaints", tags=["complaints"])


@router.get("", response_model=list[ComplaintItem])
def list_complaints(
    level: int | None = Query(default=None),
    before: datetime | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: UserRow = Depends(get_current_user),
) -> list[ComplaintItem]:
    target_level = get_active_level(db, level)
    q = select(ComplaintRow).where(ComplaintRow.level == target_level)
    if before is not None:
        q = q.where(ComplaintRow.reported_at <= before)
    rows = db.execute(q.order_by(desc(ComplaintRow.reported_at)).limit(limit)).scalars().all()
    return [
        ComplaintItem(
            complaint_id=r.complaint_id,
            victim_account=r.victim_account,
            txn_id=r.txn_id,
            amount_paise=r.amount_paise,
            reported_at=r.reported_at,
        )
        for r in rows
    ]
