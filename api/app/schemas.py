"""Pydantic response schemas for the MuleGraph API (#103)."""

from __future__ import annotations

from datetime import datetime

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
