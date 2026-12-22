"""Case actions (freeze, false_alarm, note, reopen) with atomic append-only audit logging."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from api.app.auth import get_current_user
from api.app.db import get_db
from api.app.models import AccountRow, AuditLogRow, CaseRow, UserRow
from api.app.routers.datasets import get_active_level
from api.app.schemas import AuditEntryResponse, CaseActionRequest, CaseResponse

router = APIRouter(prefix="/cases", tags=["cases"])


@router.post("/{account_id}/action", response_model=CaseResponse)
def case_action(
    account_id: str,
    body: CaseActionRequest,
    level: int | None = Query(default=None),
    db: Session = Depends(get_db),
    user: UserRow = Depends(get_current_user),
) -> CaseResponse:
    target_level = get_active_level(db, level)
    if db.get(AccountRow, (target_level, account_id)) is None:
        raise HTTPException(status_code=404, detail=f"Account {account_id} not found")

    if body.action == "reopen" and user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an admin can reopen a closed case",
        )

    now = datetime.now(UTC).replace(tzinfo=None)
    case = db.execute(
        select(CaseRow).where(CaseRow.level == target_level, CaseRow.account_id == account_id)
    ).scalar_one_or_none()
    if case is None:
        case = CaseRow(
            level=target_level,
            account_id=account_id,
            status="NEW",
            assigned_to=user.username,
            notes=[],
            created_at=now,
            updated_at=now,
        )
        db.add(case)
        db.flush()

    prev_status = case.status
    notes = list(case.notes or [])

    if body.action in ("freeze", "false_alarm") and prev_status != "NEW":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot {body.action} a case with status {prev_status}; reopen it first",
        )

    if body.action == "freeze":
        case.status = "FROZEN"
        case.assigned_to = user.username
    elif body.action == "false_alarm":
        case.status = "FALSE"
        case.assigned_to = user.username
    elif body.action == "reopen":
        case.status = "NEW"
    elif body.action == "note":
        if not body.note or not body.note.strip():
            raise HTTPException(status_code=400, detail="Note text is required")

    if body.note and body.note.strip():
        notes.append(body.note.strip())
    case.notes = notes
    case.updated_at = now

    audit = AuditLogRow(
        user_id=user.id,
        username=user.username,
        action=body.action,
        target=account_id,
        ts=now,
        detail={
            "level": target_level,
            "previous_status": prev_status,
            "new_status": case.status,
            "note": body.note.strip() if body.note and body.note.strip() else None,
        },
    )
    db.add(audit)
    # Single transaction commits both case state and audit log together
    db.commit()
    db.refresh(case)

    return CaseResponse(
        case_id=case.case_id,
        level=case.level,
        account_id=case.account_id,
        status=case.status,
        assigned_to=case.assigned_to,
        notes=list(case.notes or []),
        created_at=case.created_at,
        updated_at=case.updated_at,
    )


@router.get("/{account_id}/audit", response_model=list[AuditEntryResponse])
def get_case_audit(
    account_id: str,
    level: int | None = Query(default=None),
    db: Session = Depends(get_db),
    _: UserRow = Depends(get_current_user),
) -> list[AuditEntryResponse]:
    target_level = get_active_level(db, level)
    rows = (
        db.execute(
            select(AuditLogRow)
            .where(AuditLogRow.target == account_id)
            .order_by(desc(AuditLogRow.ts), desc(AuditLogRow.id))
        )
        .scalars()
        .all()
    )
    return [
        AuditEntryResponse(
            id=r.id,
            user=r.username,
            action=r.action,
            target=r.target,
            ts=r.ts,
            detail=dict(r.detail or {}),
        )
        for r in rows
        if (r.detail or {}).get("level") == target_level
    ]
