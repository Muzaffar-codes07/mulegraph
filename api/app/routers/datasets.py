"""Dataset listing and summary routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.app.auth import get_current_user
from api.app.db import get_db
from api.app.models import AccountRow, ComplaintRow, DatasetRow, UserRow
from api.app.schemas import DatasetInfo, DatasetSummaryResponse

router = APIRouter(prefix="/datasets", tags=["datasets"])


def get_active_level(db: Session, requested: int | None = None) -> int:
    if requested is not None:
        ds = db.get(DatasetRow, requested)
        if ds is None:
            raise HTTPException(status_code=404, detail=f"Dataset level {requested} is not loaded")
        return ds.level
    active = db.execute(select(DatasetRow).where(DatasetRow.active.is_(True))).scalar_one_or_none()
    if active is not None:
        return active.level
    first = db.execute(select(DatasetRow).order_by(DatasetRow.level)).scalars().first()
    if first is None:
        raise HTTPException(status_code=404, detail="No dataset is loaded")
    return first.level


@router.get("", response_model=list[DatasetInfo])
def list_datasets(
    db: Session = Depends(get_db),
    _: UserRow = Depends(get_current_user),
) -> list[DatasetInfo]:
    rows = db.execute(select(DatasetRow).order_by(DatasetRow.level)).scalars().all()
    return [
        DatasetInfo(
            level=r.level,
            seed=r.seed,
            loaded_at=r.loaded_at,
            active=r.active,
            n_accounts=r.n_accounts,
            n_payments=r.n_payments,
            n_rings=r.n_rings,
            start_ts=r.start_ts,
            end_ts=r.end_ts,
        )
        for r in rows
    ]


@router.get("/summary", response_model=DatasetSummaryResponse)
def dataset_summary(
    level: int | None = Query(default=None),
    db: Session = Depends(get_db),
    _: UserRow = Depends(get_current_user),
) -> DatasetSummaryResponse:
    target_level = get_active_level(db, level)
    ds = db.get(DatasetRow, target_level)
    if ds is None:
        raise HTTPException(status_code=404, detail=f"Dataset level {target_level} not loaded")

    banks = sorted(
        db.execute(
            select(AccountRow.bank_id).where(AccountRow.level == target_level).distinct()
        ).scalars()
    )
    persona_rows = db.execute(
        select(AccountRow.persona, func.count())
        .where(AccountRow.level == target_level)
        .group_by(AccountRow.persona)
    ).all()
    n_complaints = int(
        db.execute(
            select(func.count()).select_from(ComplaintRow).where(ComplaintRow.level == target_level)
        ).scalar_one()
    )

    return DatasetSummaryResponse(
        level=ds.level,
        seed=ds.seed,
        n_accounts=ds.n_accounts,
        n_payments=ds.n_payments,
        n_rings=ds.n_rings,
        n_complaints=n_complaints,
        banks=banks,
        persona_counts={str(p): int(c) for p, c in persona_rows},
        start_ts=ds.start_ts,
        end_ts=ds.end_ts,
    )
