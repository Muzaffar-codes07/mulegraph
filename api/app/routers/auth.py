"""Authentication routes: POST /auth/login, GET /auth/me (#33)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.app.auth import create_access_token, dummy_verify, get_current_user, verify_password
from api.app.db import get_db
from api.app.models import UserRow

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    role: str
    name: str


class UserResponse(BaseModel):
    id: int
    username: str
    name: str
    role: str


@router.post("/login", response_model=LoginResponse)
def login(body: LoginRequest, db: Annotated[Session, Depends(get_db)]) -> LoginResponse:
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
    return LoginResponse(
        access_token=create_access_token(user),
        role=user.role,
        name=user.name,
    )


@router.get("/me", response_model=UserResponse)
def me(user: Annotated[UserRow, Depends(get_current_user)]) -> UserResponse:
    return UserResponse(id=user.id, username=user.username, name=user.name, role=user.role)
