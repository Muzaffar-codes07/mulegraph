"""Tests for the single-page freeze request HTML template (#73)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import jinja2

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE_PATH = ROOT / "api" / "app" / "templates" / "freeze_request.html"
TRACE_FIXTURE_PATH = ROOT / "web" / "src" / "api" / "fixtures" / "trace.json"
COMPLAINTS_FIXTURE_PATH = ROOT / "web" / "src" / "api" / "fixtures" / "complaints.json"


def _render_freeze_request(context: dict) -> str:
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(TEMPLATE_PATH.parent),
        autoescape=jinja2.select_autoescape(["html"]),
    )
    return env.get_template(TEMPLATE_PATH.name).render(**context)


def _sample_context() -> dict:
    trace = json.loads(TRACE_FIXTURE_PATH.read_text(encoding="utf-8"))
    complaints = json.loads(COMPLAINTS_FIXTURE_PATH.read_text(encoding="utf-8"))
    complaint = next(c for c in complaints if c["complaint_id"] == "C0221")
    return {
        **trace,
        "complaint_id": complaint["complaint_id"],
        "victim_account": complaint["victim_account"],
        "rule": "fifo",
        "investigator_name": "Priya Nair",
    }


def test_freeze_request_renders_trace_fixture_in_indian_rupees() -> None:
    html = _render_freeze_request(_sample_context())

    # Complaint, date, and top-level amounts in Indian rupee format.
    assert "C0221" in html
    assert "TRC-C0221-FIFO" in html
    assert "A008812" in html
    assert "04 Jul 2026, 23:10 IST" in html
    assert "₹1,95,000" in html  # stolen_paise = 19500000
    assert "₹75,000" in html  # lost_to_cashout_paise = 7500000
    assert "₹12,000" in html  # untraced_paise = 1200000
    assert "₹1,08,000" in html  # total recoverable = 10800000

    # Per-bank grouping with fictional bank names only and recoverable amounts.
    for expected in (
        "Bank B (2 accounts)",
        "Bank Recoverable: ₹35,000",
        "Bank C (1 account)",
        "Bank F (1 account)",
        "Bank H (1 account)",
        "A015520",
        "₹28,000",
        "A010482",
        "₹27,000",
        "A009114",
        "₹20,000",
        "A012207",
        "₹18,000",
        "A016738",
        "₹15,000",
    ):
        assert expected in html

    # Bank B appears once as a grouped heading containing both of its accounts.
    assert html.count("Bank B (2 accounts)") == 1
    assert not re.search(r"\b(?:HDFC|ICICI|SBI|Axis|Kotak|Yes Bank|PNB)\b", html, re.IGNORECASE)


def test_freeze_request_is_offline_and_single_page_printable() -> None:
    raw_template = TEMPLATE_PATH.read_text(encoding="utf-8")
    html = _render_freeze_request(_sample_context())

    for content in (raw_template, html):
        assert "http://" not in content.lower()
        assert "https://" not in content.lower()
        assert "@import" not in content.lower()
        assert "<link" not in content.lower()
        assert "<img" not in content.lower()

    assert "@page" in html
    assert "size: A4" in html
    assert "page-break-inside: avoid" in html


def test_indian_rupee_formatting_edge_cases() -> None:
    html = _render_freeze_request(
        {
            "complaint_id": "C9999",
            "as_of": "2026-07-05T09:05:00",
            "stolen_paise": 100000000,  # ₹10,00,000
            "lost_to_cashout_paise": 0,  # ₹0
            "untraced_paise": 45050,  # ₹450.50
            "freeze_list": [
                {
                    "account_id": "A000001",
                    "bank": "A",
                    "tainted_held_paise": 1234505,  # ₹12,345.05
                    "recoverable_paise": 1234505,
                }
            ],
        }
    )

    assert "₹10,00,000" in html
    assert "₹0" in html
    assert "₹450.50" in html
    assert "₹12,345.05" in html
    assert "Bank A (1 account)" in html


def test_freeze_request_handles_empty_freeze_list() -> None:
    html = _render_freeze_request(
        {
            "complaint_id": "C0001",
            "as_of": "2026-07-01T12:00:00",
            "stolen_paise": 500000,
            "lost_to_cashout_paise": 500000,
            "untraced_paise": 0,
            "freeze_list": [],
        }
    )

    assert "No accounts currently hold recoverable funds" in html
    assert "₹5,000" in html
