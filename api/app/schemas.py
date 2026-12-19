"""Pydantic request/response schemas matching 06 Protocol and data."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    level: int | None


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    role: str
    name: str
    username: str


class UserResponse(BaseModel):
    id: int
    username: str
    name: str
    role: str


class DatasetInfo(BaseModel):
    level: int
    seed: int
    loaded_at: datetime
    active: bool
    n_accounts: int
    n_payments: int
    n_rings: int
    start_ts: str
    end_ts: str


class DatasetSummaryResponse(BaseModel):
    level: int
    seed: int
    n_accounts: int
    n_payments: int
    n_rings: int
    n_complaints: int
    banks: list[str]
    persona_counts: dict[str, int]
    start_ts: str
    end_ts: str


class AlertItem(BaseModel):
    rank: int
    account_id: str
    bank: str
    persona: str
    score: float
    status: str
    top_reason: str


class AlertsResponse(BaseModel):
    day: int
    at: str
    model: str
    items: list[AlertItem]


class ReasonItem(BaseModel):
    text: str
    feature: str
    value: float | int
    shap: float


class RecentPaymentItem(BaseModel):
    txn_id: int
    ts: datetime
    direction: Literal["in", "out"]
    counterparty: str
    amount_paise: int
    channel: str


class AccountListItem(BaseModel):
    account_id: str
    bank: str
    persona: str
    opened_at: datetime
    initial_balance_paise: int


class AccountsListResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[AccountListItem]


class AccountDetailResponse(BaseModel):
    account_id: str
    bank: str
    persona: str
    opened_at: datetime
    balance_paise: int
    score: float | None
    status: str
    reasons: list[ReasonItem]
    recent_payments: list[RecentPaymentItem]


class GraphNode(BaseModel):
    id: str
    bank: str
    score: float | None
    status: str
    center: bool


class GraphEdge(BaseModel):
    src: str
    dst: str
    count: int
    amount_paise: int
    last_ts: datetime


class AccountGraphResponse(BaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge]


class PaymentListItem(BaseModel):
    txn_id: int
    ts: datetime
    src_account: str
    dst_account: str
    amount_paise: int
    channel: str
    src_bank: str
    dst_bank: str


class PaymentsListResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[PaymentListItem]


class CaseActionRequest(BaseModel):
    action: Literal["freeze", "false_alarm", "note", "reopen"]
    note: str | None = None


class CaseResponse(BaseModel):
    case_id: int
    level: int
    account_id: str
    status: str
    assigned_to: str | None
    notes: list[str]
    created_at: datetime
    updated_at: datetime


class AuditEntryResponse(BaseModel):
    id: int
    user: str
    action: str
    target: str
    ts: datetime
    detail: dict[str, Any]


class ComplaintItem(BaseModel):
    complaint_id: str
    victim_account: str
    txn_id: int
    amount_paise: int
    reported_at: datetime


class TraceRequest(BaseModel):
    complaint_id: str
    rule: Literal["fifo", "proportional"] = "fifo"
    max_hops: int = Field(default=4, ge=1, le=6)
    window_days: int = Field(default=7, ge=1, le=30)


class TraceNode(BaseModel):
    id: str
    label: str
    hop: int


class TraceLink(BaseModel):
    source: str
    target: str
    amount_paise: int


class FreezeListRow(BaseModel):
    account_id: str
    bank: str
    tainted_held_paise: int
    recoverable_paise: int


class TraceResponse(BaseModel):
    trace_id: str
    as_of: datetime
    rule: str
    stolen_paise: int
    lost_to_cashout_paise: int
    untraced_paise: int
    nodes: list[TraceNode]
    links: list[TraceLink]
    freeze_list: list[FreezeListRow]
    engine: str = "integration_adapter"


class AdminLevelRequest(BaseModel):
    level: int


class AdminLevelResponse(BaseModel):
    level: int


class AdminResetResponse(BaseModel):
    cases_deleted: int
    audit_deleted: int


class RevealResponse(BaseModel):
    day: int
    mules: list[str]
