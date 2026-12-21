"""Authentication routes: POST /auth/login, GET /auth/me."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.app.auth import create_access_token, dummy_verify, get_current_user, verify_password
from api.app.db import get_db
from api.app.models import UserRow
from api.app.schemas import LoginRequest, LoginResponse, UserResponse

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=LoginResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)) -> LoginResponse:
    user = db.execute(select(UserRow).where(UserRow.username == body.username)).scalar_one_or_none()
    if user is None:
        dummy_verify(body.password)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )
    token = create_access_token(user)
    return LoginResponse(
        access_token=token,
        role=user.role,
        name=user.name,
        username=user.username,
    )


@router.get("/me", response_model=UserResponse)
def me(user: UserRow = Depends(get_current_user)) -> UserResponse:
    return UserResponse(id=user.id, username=user.username, name=user.name, role=user.role)
