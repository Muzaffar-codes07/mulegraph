"""Case actions (freeze, false_alarm, note, reopen) and audit history (#118 / #103)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from api.app.auth import get_current_user
from api.app.db import get_db
from api.app.models import AccountRow, AuditLogRow, CaseRow, DatasetRow, UserRow

router = APIRouter(prefix="/cases", tags=["cases"])

CaseAction = Literal["freeze", "false_alarm", "note", "reopen"]
CaseStatus = Literal["NEW", "FROZEN", "FALSE"]


class CaseActionRequest(BaseModel):
    action: CaseAction
    note: str | None = None


class CaseResponse(BaseModel):
    case_id: int
    level: int
    account_id: str
    status: CaseStatus
    assigned_to: str | None
    notes: list[str]
    created_at: datetime
    updated_at: datetime


class AuditEntryResponse(BaseModel):
    user: str
    action: CaseAction
    ts: datetime
    detail: dict[str, str]


def _audit_target(level: int, account_id: str) -> str:
    return f"case:{level}:{account_id}"


def _require_active_account(db: Session, account_id: str) -> tuple[DatasetRow, AccountRow]:
    dataset = db.scalar(select(DatasetRow).where(DatasetRow.active.is_(True)))
    if dataset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active dataset loaded",
        )
    account = db.scalar(
        select(AccountRow).where(
            AccountRow.level == dataset.level,
            AccountRow.account_id == account_id,
        )
    )
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Account {account_id!r} not found",
        )
    return dataset, account


@router.post("/{account_id}/action", response_model=CaseResponse)
def case_action(
    account_id: str,
    body: CaseActionRequest,
    user: Annotated[UserRow, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> CaseResponse:
    if user.role not in {"investigator", "admin"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Investigator or admin role required",
        )
    if body.action == "reopen" and user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an admin can reopen a case",
        )

    clean_note = body.note.strip() if body.note is not None else ""
    if body.action == "note" and not clean_note:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Note text is required",
        )

    dataset, _account = _require_active_account(db, account_id)

    case = db.scalar(
        select(CaseRow).where(
            CaseRow.level == dataset.level,
            CaseRow.account_id == account_id,
        )
    )
    current_status = case.status if case is not None else "NEW"

    if body.action in {"freeze", "false_alarm"} and current_status != "NEW":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot {body.action} a case with status {current_status}; reopen it first",
        )

    now = datetime.now(UTC).replace(tzinfo=None)
    if case is None:
        case = CaseRow(
            level=dataset.level,
            account_id=account_id,
            status="NEW",
            assigned_to=user.username,
            notes=[],
            created_at=now,
            updated_at=now,
        )
        db.add(case)

    if body.action == "freeze":
        case.status = "FROZEN"
        case.assigned_to = user.username
    elif body.action == "false_alarm":
        case.status = "FALSE"
        case.assigned_to = user.username
    elif body.action == "reopen":
        case.status = "NEW"

    if clean_note:
        notes = list(case.notes or [])
        notes.append(clean_note)
        case.notes = notes
    case.updated_at = now

    detail: dict[str, str] = {"note": clean_note} if clean_note else {}
    audit = AuditLogRow(
        user_id=user.id,
        username=user.username,
        action=body.action,
        target=_audit_target(dataset.level, account_id),
        ts=now,
        detail=detail,
    )
    db.add(audit)

    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    db.refresh(case)

    return CaseResponse(
        case_id=case.case_id,
        level=case.level,
        account_id=case.account_id,
        status=case.status,  # type: ignore[arg-type]
        assigned_to=case.assigned_to,
        notes=list(case.notes or []),
        created_at=case.created_at,
        updated_at=case.updated_at,
    )


@router.get("/{account_id}/audit", response_model=list[AuditEntryResponse])
def get_case_audit(
    account_id: str,
    _user: Annotated[UserRow, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[AuditEntryResponse]:
    dataset, _account = _require_active_account(db, account_id)
    rows = db.scalars(
        select(AuditLogRow)
        .where(AuditLogRow.target == _audit_target(dataset.level, account_id))
        .order_by(AuditLogRow.ts.asc(), AuditLogRow.id.asc())
    ).all()
    return [
        AuditEntryResponse(
            user=row.username,
            action=row.action,  # type: ignore[arg-type]
            ts=row.ts,
            detail={k: str(v) for k, v in (row.detail or {}).items() if k == "note" and v},
        )
        for row in rows
    ]
