"""Admin endpoints for switching active dataset level and resetting cases (#122 / #103)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from api.app.auth import require_admin
from api.app.db import get_db
from api.app.models import AuditLogRow, CaseRow, DatasetRow, UserRow

router = APIRouter(prefix="/admin", tags=["admin"])


class SwitchLevelRequest(BaseModel):
    level: int


class SwitchLevelResponse(BaseModel):
    level: int


class ResetCasesResponse(BaseModel):
    cases_deleted: int


@router.post("/level", response_model=SwitchLevelResponse)
def switch_level(
    body: SwitchLevelRequest,
    _admin: Annotated[UserRow, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> SwitchLevelResponse:
    """Switch the active dataset to another loaded level."""
    datasets = db.scalars(select(DatasetRow)).all()
    target = next((row for row in datasets if row.level == body.level), None)
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Level {body.level} is not loaded",
        )

    for row in datasets:
        row.active = row.level == body.level

    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise

    return SwitchLevelResponse(level=target.level)


@router.post("/reset", response_model=ResetCasesResponse)
def reset_cases(
    admin: Annotated[UserRow, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> ResetCasesResponse:
    """Clear all cases while preserving audit history and recording who reset."""
    result = db.execute(delete(CaseRow))
    deleted = int(result.rowcount or 0)

    now = datetime.now(UTC).replace(tzinfo=None)
    db.add(
        AuditLogRow(
            user_id=admin.id,
            username=admin.username,
            action="reset",
            target="cases",
            ts=now,
            detail={"cases_deleted": deleted},
        )
    )

    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise

    return ResetCasesResponse(cases_deleted=deleted)
