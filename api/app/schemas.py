"""Pydantic response schemas for the MuleGraph API (#103)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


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
    at: datetime
    items: list[AlertItem]


class ReasonItem(BaseModel):
    text: str
    feature: str
    value: float
    shap: float


class RecentPaymentItem(BaseModel):
    txn_id: int
    ts: datetime
    direction: Literal["in", "out"]
    counterparty: str
    amount_paise: int


class AccountResponse(BaseModel):
    account_id: str
    bank: str
    persona: str
    opened_at: datetime
    balance_paise: int
    score: float
    status: str
    reasons: list[ReasonItem]
    recent_payments: list[RecentPaymentItem]


class GraphNodeItem(BaseModel):
    id: str
    bank: str
    score: float
    status: str
    center: bool


class GraphEdgeItem(BaseModel):
    src: str
    dst: str
    count: int
    amount_paise: int
    last_ts: datetime


class AccountGraphResponse(BaseModel):
    nodes: list[GraphNodeItem]
    edges: list[GraphEdgeItem]
