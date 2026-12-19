"""Results router and admin-only replay reveal.

This is the ONLY API router allowed to read accounts_truth / payments_truth.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.app.auth import get_current_user, require_admin
from api.app.db import get_db
from api.app.models import AccountTruthRow, ResultRow, UserRow
from api.app.routers.datasets import get_active_level
from api.app.schemas import RevealResponse

router = APIRouter(tags=["results"])

MULE_ROLES = ("mule_l1", "mule_l2", "cashout")


@router.get("/results")
def get_results(
    db: Session = Depends(get_db),
    _: UserRow = Depends(get_current_user),
) -> dict[str, dict]:
    rows = db.execute(select(ResultRow).order_by(ResultRow.exp_id)).scalars().all()
    return {r.exp_id: r.body for r in rows}


@router.get("/replay/{day}/reveal", response_model=RevealResponse)
def reveal_replay_truth(
    day: int,
    level: int | None = Query(default=None),
    db: Session = Depends(get_db),
    _: UserRow = Depends(require_admin),
) -> RevealResponse:
    """Admin-only reveal endpoint called after replay finishes."""
    target_level = get_active_level(db, level)
    rows = (
        db.execute(
            select(AccountTruthRow.account_id).where(
                AccountTruthRow.level == target_level,
                AccountTruthRow.role.in_(MULE_ROLES),
            )
        )
        .scalars()
        .all()
    )
    return RevealResponse(day=day, mules=sorted(str(x) for x in rows))
