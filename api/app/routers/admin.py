"""Admin routes: switch active dataset difficulty level and reset demo cases."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from api.app.auth import require_admin
from api.app.db import get_db
from api.app.models import AuditLogRow, CaseRow, DatasetRow, UserRow
from api.app.schemas import AdminLevelRequest, AdminLevelResponse, AdminResetResponse

router = APIRouter(prefix="/admin", tags=["admin"])


@router.post("/level", response_model=AdminLevelResponse)
def switch_level(
    body: AdminLevelRequest,
    db: Session = Depends(get_db),
    admin: UserRow = Depends(require_admin),
) -> AdminLevelResponse:
    target = db.get(DatasetRow, body.level)
    if target is None:
        raise HTTPException(status_code=404, detail=f"Dataset level {body.level} is not loaded")

    for row in db.execute(select(DatasetRow)).scalars().all():
        row.active = row.level == body.level

    db.add(
        AuditLogRow(
            user_id=admin.id,
            username=admin.username,
            action="switch_level",
            target=f"level:{body.level}",
            ts=datetime.now(UTC),
            detail={"level": body.level},
        )
    )
    db.commit()
    return AdminLevelResponse(level=body.level)


@router.post("/reset", response_model=AdminResetResponse)
def reset_cases(
    db: Session = Depends(get_db),
    admin: UserRow = Depends(require_admin),
) -> AdminResetResponse:
    """Reset case statuses for a fresh demo while preserving the audit trail."""
    cases_deleted = int(db.execute(select(func.count()).select_from(CaseRow)).scalar_one())

    db.execute(delete(CaseRow))
    db.add(
        AuditLogRow(
            user_id=admin.id,
            username=admin.username,
            action="admin_reset",
            target="cases",
            ts=datetime.now(UTC),
            detail={"cases_deleted": cases_deleted},
        )
    )
    db.commit()
    return AdminResetResponse(cases_deleted=cases_deleted, audit_deleted=0)
