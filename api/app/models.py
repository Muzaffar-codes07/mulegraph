"""PostgreSQL ORM schema for MuleGraph (06 Protocol and data).

Truth tables live at the bottom and are only read by api/app/routers/results.py.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from api.app.db import Base


class DatasetRow(Base):
    __tablename__ = "datasets"

    level: Mapped[int] = mapped_column(Integer, primary_key=True)
    seed: Mapped[int] = mapped_column(Integer, nullable=False, default=42)
    loaded_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    n_accounts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    n_payments: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    n_rings: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    start_ts: Mapped[str] = mapped_column(String(32), nullable=False, default="2026-06-01T00:00:00")
    end_ts: Mapped[str] = mapped_column(String(32), nullable=False, default="2026-07-16T00:00:00")


class UserRow(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)  # investigator | admin
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)


class BankRow(Base):
    __tablename__ = "banks"

    bank_id: Mapped[str] = mapped_column(String(8), primary_key=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)


class AccountRow(Base):
    __tablename__ = "accounts"

    level: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    bank_id: Mapped[str] = mapped_column(String(8), nullable=False, index=True)
    persona: Mapped[str] = mapped_column(String(32), nullable=False)
    opened_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    initial_balance_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)


class PaymentRow(Base):
    __tablename__ = "payments"

    level: Mapped[int] = mapped_column(Integer, primary_key=True)
    txn_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    src_account: Mapped[str] = mapped_column(String(32), nullable=False)
    dst_account: Mapped[str] = mapped_column(String(32), nullable=False)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    src_bank: Mapped[str] = mapped_column(String(8), nullable=False)
    dst_bank: Mapped[str] = mapped_column(String(8), nullable=False)

    __table_args__ = (
        Index("ix_payments_level_src_ts", "level", "src_account", "ts"),
        Index("ix_payments_level_dst_ts", "level", "dst_account", "ts"),
        Index("ix_payments_level_ts", "level", "ts"),
    )


class ScoreRow(Base):
    __tablename__ = "scores"

    level: Mapped[int] = mapped_column(Integer, primary_key=True)
    model: Mapped[str] = mapped_column(String(32), primary_key=True)
    checkpoint_ts: Mapped[datetime] = mapped_column(DateTime, primary_key=True)
    account_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    score: Mapped[float] = mapped_column(Float, nullable=False)


class ExplanationRow(Base):
    __tablename__ = "explanations"

    level: Mapped[int] = mapped_column(Integer, primary_key=True)
    model: Mapped[str] = mapped_column(String(32), primary_key=True)
    checkpoint_ts: Mapped[datetime] = mapped_column(DateTime, primary_key=True)
    account_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    factors: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    text: Mapped[str] = mapped_column(Text, nullable=False, default="")


class ComplaintRow(Base):
    __tablename__ = "complaints"

    level: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    victim_account: Mapped[str] = mapped_column(String(32), nullable=False)
    txn_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reported_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)


class CaseRow(Base):
    __tablename__ = "cases"

    case_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    level: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    account_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="NEW"
    )  # NEW|FROZEN|FALSE
    assigned_to: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notes: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    __table_args__ = (UniqueConstraint("level", "account_id", name="uq_cases_level_account"),)


class AuditLogRow(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    username: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    ts: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class ResultRow(Base):
    __tablename__ = "results"

    exp_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    level: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    body: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


# ---- Ground-truth tables (protected: read only by results router) ----


class AccountTruthRow(Base):
    __tablename__ = "accounts_truth"

    level: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    ring_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    recruited_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    first_scam_in_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class PaymentTruthRow(Base):
    __tablename__ = "payments_truth"

    level: Mapped[int] = mapped_column(Integer, primary_key=True)
    txn_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    scam_case_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
