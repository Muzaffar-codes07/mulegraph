"""Plain-English sentence templates for account risk factors (#56)."""

import math
from collections.abc import Callable

import numpy as np
import pandas as pd

NETWORK_PATTERN = "Connected to accounts that behave like mules"
NETWORK_PATTERN_LOW = "Its connections look like those of ordinary accounts"

TemplateFn = Callable[[float | None, pd.Series], str]


def _finite(value: object) -> float | None:
    if value is None or pd.isna(value):
        return None
    num = float(value)
    return num if math.isfinite(num) else None


def _format_rupees(amount: float) -> str:
    whole = round(max(0.0, amount))
    digits = str(whole)
    if len(digits) <= 3:
        return f"₹{digits}"
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while len(head) > 2:
        groups.append(head[-2:])
        head = head[:-2]
    groups.append(head)
    return f"₹{','.join(reversed(groups))},{tail}"


def _rupees_from_log(value: float | None) -> str | None:
    if value is None:
        return None
    return _format_rupees(float(np.expm1(max(0.0, value))))


def _plural(n: int, singular: str, plural: str | None = None) -> str:
    return singular if n == 1 else (plural or f"{singular}s")


def _count_sentence(
    value: float | None,
    zero: str,
    template: str,
    noun: str,
    missing: str,
    plural: str | None = None,
) -> str:
    if value is None:
        return missing
    n = max(0, round(value))
    if n == 0:
        return zero
    return template.format(n=n, noun=_plural(n, noun, plural))


def _amt_sentence(value: float | None, verb: str, window: str, missing: str) -> str:
    rupees = _rupees_from_log(value)
    if rupees is None:
        return missing
    return f"{verb} {rupees} in the {window}"


def _share_sentence(value: float | None, zero: str, template: str, missing: str) -> str:
    if value is None:
        return missing
    pct = max(0, round(value * 100))
    if pct == 0:
        return zero
    return template.format(pct=pct)


def _rupees_value(features: pd.Series, name: str) -> float | None:
    if features is None:
        return None
    logged = _finite(features.get(name))
    if logged is None:
        return None
    return float(np.expm1(max(0.0, logged)))


def _pass_through(value: float | None, features: pd.Series) -> str:
    if value is None:
        return "24-hour pass-through rate unavailable"
    pct = max(0, round(value * 100))
    if pct == 0:
        return "Sent none of the incoming money out in the last 24 hours"
    money_in = _rupees_value(features, "in_amt_24h")
    money_out = _rupees_value(features, "out_amt_24h")
    if money_in is not None and money_out is not None:
        if round(money_in) == 0:
            return (
                f"Sent {_format_rupees(money_out)} in the last 24 hours without receiving anything"
            )
        if money_out > money_in:
            return "Sent more money out than came in during the last 24 hours"
    elif pct > 100:
        return "Sent more money out than came in during the last 24 hours"
    dwell = _finite(features.get("dwell_median_min")) if features is not None else None
    if dwell is not None:
        mins = max(1, round(dwell))
        return f"Sent {pct}% of incoming money out within {mins} {_plural(mins, 'minute')}"
    return f"Sent {pct}% of incoming money out in the last 24 hours"


def _dwell(value: float | None, _: pd.Series) -> str:
    if value is None:
        return "No money sent on in the last 7 days"
    mins = round(max(0.0, value))
    if mins < 1:
        return "Forwarded incoming money in under 1 minute on average"
    return f"Typically forwarded incoming money within {mins} {_plural(mins, 'minute')}"


def _age(value: float | None, _: pd.Series) -> str:
    if value is None:
        return "Account age unavailable"
    days = round(max(0.0, value))
    if days < 1:
        return "Account opened less than a day ago"
    return f"Account is {days} {_plural(days, 'day')} old"


def _dormant(value: float | None, _: pd.Series) -> str:
    if value is None:
        return "Prior inactivity record unavailable"
    days = round(max(0.0, value))
    if days == 0:
        return "Active with no dormant gap before this week"
    return f"Longest quiet period before this week: {days} {_plural(days, 'day')}"


def _balance_ratio(value: float | None, _: pd.Series) -> str:
    if value is None:
        return "Balance comparison unavailable"
    ratio = max(0.0, value)
    if ratio >= 2.0:
        return f"Current balance is {ratio:.1f}× its 30-day average"
    pct = round(ratio * 100)
    return f"Current balance is {pct}% of its 30-day average"


TEMPLATES: dict[str, TemplateFn] = {
    "in_count_24h": lambda v, _: _count_sentence(
        v,
        "Received no payments in the last 24 hours",
        "Received {n} {noun} in the last 24 hours",
        "payment",
        "Incoming 24-hour payment count unavailable",
    ),
    "out_count_24h": lambda v, _: _count_sentence(
        v,
        "Sent no payments in the last 24 hours",
        "Sent {n} {noun} in the last 24 hours",
        "payment",
        "Outgoing 24-hour payment count unavailable",
    ),
    "in_amt_24h": lambda v, _: _amt_sentence(
        v, "Received", "last 24 hours", "Incoming 24-hour amount unavailable"
    ),
    "out_amt_24h": lambda v, _: _amt_sentence(
        v, "Sent", "last 24 hours", "Outgoing 24-hour amount unavailable"
    ),
    "in_amt_7d": lambda v, _: _amt_sentence(
        v, "Received", "last 7 days", "Incoming 7-day amount unavailable"
    ),
    "out_amt_7d": lambda v, _: _amt_sentence(
        v, "Sent", "last 7 days", "Outgoing 7-day amount unavailable"
    ),
    "pass_through_24h": _pass_through,
    "dwell_median_min": _dwell,
    "new_senders_24h": lambda v, _: _count_sentence(
        v,
        "No new senders in the last 24 hours",
        "Received money from {n} new {noun} in the last 24 hours",
        "sender",
        "New-sender count unavailable for the last 24 hours",
    ),
    "uniq_cp_7d": lambda v, _: _count_sentence(
        v,
        "No counterparties in the last 7 days",
        "Transacted with {n} {noun} in the last 7 days",
        "account",
        "7-day counterparty count unavailable",
        plural="different accounts",
    ),
    "fan_in_7d": lambda v, _: _count_sentence(
        v,
        "Received money from no senders in the last 7 days",
        "Received money from {n} {noun} in the last 7 days",
        "sender",
        "7-day sender count unavailable",
        plural="different senders",
    ),
    "fan_out_7d": lambda v, _: _count_sentence(
        v,
        "Sent money to no accounts in the last 7 days",
        "Sent money to {n} {noun} in the last 7 days",
        "receiver",
        "7-day receiver count unavailable",
        plural="different receivers",
    ),
    "night_share_7d": lambda v, _: _share_sentence(
        v,
        "No payments between midnight and 5 am",
        "{pct}% of payments were made between midnight and 5 am",
        "Late-night payment share unavailable",
    ),
    "round_share_7d": lambda v, _: _share_sentence(
        v,
        "No payments in exact multiples of ₹1,000",
        "{pct}% of payments were exact multiples of ₹1,000",
        "Round-amount payment share unavailable",
    ),
    "account_age_days": _age,
    "dormant_days_before": _dormant,
    "cross_bank_share_7d": lambda v, _: _share_sentence(
        v,
        "All counterparties are at the same bank",
        "{pct}% of counterparties are at other banks",
        "Cross-bank counterparty share unavailable",
    ),
    "balance_ratio": _balance_ratio,
}


def render(factors: list[dict], features: pd.Series) -> list[str]:
    """Turn each {feature, value, shap} factor into a plain-English sentence."""
    sentences: list[str] = []
    for factor in factors:
        name = factor["feature"]
        if name == "network_pattern":
            shap = _finite(factor.get("shap"))
            low = shap is not None and shap < 0
            sentences.append(NETWORK_PATTERN_LOW if low else NETWORK_PATTERN)
            continue
        template = TEMPLATES.get(name)
        if template is None:
            raise KeyError(f"No sentence template for feature: {name}")
        raw = factor.get("value")
        if raw is None and features is not None:
            raw = features.get(name)
        sentences.append(template(_finite(raw), features))
    return sentences
