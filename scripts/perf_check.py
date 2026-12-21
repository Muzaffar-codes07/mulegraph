"""Performance verification script for NFR-01 against a running MuleGraph API.

Usage:
    python scripts/perf_check.py --base-url http://localhost:8000
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from typing import Any


def _request_json(
    url: str,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    token: str | None = None,
) -> tuple[float, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=15) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    elapsed = time.perf_counter() - t0
    return elapsed, body


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify NFR-01 API latency budgets.")
    parser.add_argument("--base-url", default="http://localhost:8000", help="API base URL")
    parser.add_argument("--username", default="priya", help="Investigator or admin username")
    parser.add_argument(
        "--password",
        default=os.getenv("MULEGRAPH_PASSWORD", "priya123"),
        help="Password (defaults to MULEGRAPH_PASSWORD env var or seeded demo password)",
    )
    args = parser.parse_args()
    base = args.base_url.rstrip("/")

    try:
        t_health, _ = _request_json(f"{base}/health")
        _, login_data = _request_json(
            f"{base}/auth/login",
            method="POST",
            payload={"username": args.username, "password": args.password},
        )
        token = login_data["access_token"]
    except (urllib.error.URLError, KeyError) as exc:
        print(f"ERROR: could not connect/login to {base}: {exc}", file=sys.stderr)
        return 1

    t_alerts, alerts = _request_json(f"{base}/alerts?limit=50", token=token)
    items = alerts.get("items", []) if isinstance(alerts, dict) else alerts
    account_id = items[0]["account_id"] if items else "A000001"

    t_account, _ = _request_json(f"{base}/accounts/{account_id}", token=token)

    t_complaints, complaints = _request_json(f"{base}/complaints?limit=1", token=token)
    comp_items = complaints.get("items", []) if isinstance(complaints, dict) else complaints
    t_trace = 0.0
    if comp_items:
        cid = comp_items[0]["complaint_id"]
        t_trace, _ = _request_json(
            f"{base}/trace",
            method="POST",
            payload={"complaint_id": cid, "rule": "fifo", "max_hops": 4},
            token=token,
        )

    checks = [
        ("GET /health", t_health, 0.5),
        ("GET /alerts", t_alerts, 1.0),
        (f"GET /accounts/{account_id}", t_account, 2.0),
        ("GET /complaints", t_complaints, 1.0),
    ]
    if comp_items:
        checks.append(("POST /trace", t_trace, 3.0))

    failed = False
    for name, elapsed, budget in checks:
        status = "PASS" if elapsed <= budget else "FAIL"
        if status == "FAIL":
            failed = True
        print(f"[{status}] {name:<26} {elapsed:.3f}s (budget <= {budget:.1f}s)")

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
