# Saharsha — Report Notes

## Week 1 (2026-12-19): Audit, Simulator, and Backend Foundation

### What was implemented
- **Simulator (`mulegraph/sim/`):** Deterministic, agent-based UPI-style simulator supporting `--toy` (200 accounts, 1 ring) and full difficulty levels 1–5 (`configs/sim/level1..5.yaml`).
  - `banks.py`: Fictional banks `A`–`H` with per-bank `CASH_*` ATM cash-out sinks.
  - `personas.py`: Four human personas (student 25%, salaried 35%, shopkeeper 15%, elderly 15%) + merchants (10%), diurnal UPI hour-of-day activity curve, family links, opening balances.
  - `lookalikes.py`: Four innocent look-alike behaviours (shopkeeper forwarding, festival/society pools, group bill splitting, salary-day bursts), guaranteed `>=` mule count.
  - `gangs.py`: Digital arrest, investment, and job scams; multi-bank ring recruitment spread across train/test windows; difficulty dial knobs (camouflage, forwarding delay, hops, split sizes, mule account age).
  - `ledger.py`: Exact integer-paise taint ledger enforcing strict conservation (`stolen == held + cashed_out`).
  - `complaints.py`: Victim complaints with 0.7 reporting probability and log-normal delay clipped to `[1h, 72h]`.
  - `world.py` & `__main__.py`: Batched list/NumPy simulation loop with CLI (`python -m mulegraph.sim run`).
- **Backend (`api/`):**
  - SQLAlchemy 2 ORM models (`api/app/models.py`) + Alembic initial migration (`0001_initial_schema.py`) matching `06 Protocol and data`.
  - Idempotent Parquet/results loader (`api/app/loader.py`).
  - FastAPI routers for `auth`, `datasets`, `accounts`, `alerts`, `cases`, `complaints`, `trace`, `results`, `admin`, and `replay` WebSocket.
  - JWT (8h expiry) + bcrypt auth with `investigator` and `admin` roles; atomic case actions + append-only `audit_log`.
  - Clean integration adapters for Muzaffar's `mulegraph.queue.queue_at` and `mulegraph.trace.trace`.
- **Replay UI (`web/src/pages/Replay.tsx`):** Standalone React replay page with day/speed controls, start/pause/resume/stop, payment ticker, live top-50 queue table, and admin-only ground-truth reveal after completion.

### Key design decisions
- **Non-negative balances + exact taint conservation:** Every account tracks `clean_avail = balance - tainted_total`. Normal and look-alike payments only spend `clean_avail`; gang layering moves `min(held, amount, balance)` via `TaintLedger`. This prevents negative balances and guarantees zero taint leakage or rounding drift.
- **No ground-truth leakage:** `tests/test_no_truth_leak.py` enforces that only `mulegraph/sim/` writes truth and only `api/app/routers/results.py` reads it (12/12 passing).
- **Clean teammate boundaries:** Trace and alert queue routers dynamically import Muzaffar's modules when available and fall back to clearly labelled contract-compatible adapters otherwise.

### Problems encountered & resolutions
- `OverflowError` from `10**19` in `np.int64` array → replaced with `np.iinfo(np.int64).max`.
- Duplicate `txn_id` after `_run_income_credits` returned stale `txn_id` parameter → removed parameter/return so `nonlocal txn_id` increments strictly monotonically.
- Negative `rng.integers` dimension in small ring counts (`n_rings < 30`) → scaled `n_test_rings` safely for small configs while preserving `>=18` test rings for full 60–80 ring datasets.
- Local Windows Application Control blocks unsigned `.pyd` files (`_ssl.pyd`, `hypothesis._native`) in `uv`-managed CPython 3.11 → documented and verified lint + all 47 simulator/contract/leak tests locally; API tests run on Linux CI via GitHub Actions.

### Tests verified
- `ruff check .` → 0 errors
- `ruff format --check .` → 47 files formatted
- `pytest -p no:hypothesis -m "not slow"` (io, truth, no_truth_leak, sim) → **47/47 passed**
- Toy dataset generated: `data/sim/toy_seed42/` (200 accounts, 3,761 payments, 3 complaints, 1 ring)

## Update (2026-12-21): Remaining Weekly Deliverables Completed

- **B20 — NPCI Calibration Notebook (`notebooks/calibration.ipynb`):** Verified `level3_seed42` (1,152,486 payments) against NPCI UPI Product Statistics: mean ticket size ₹1,121.97 (within 20% of ₹1,400), P2P/P2M value split 59.8%/40.2% (within 1% of 60%/40%), and 24-hour diurnal curve (`r = 0.9994`, TVD `< 0.20`).
- **B18 & Wk 9 Report (`docs/report/`):** Added project report outline (`docs/report/README.md`) and Saharsha's chapter drafts for Chapter 2 (UPI/NPCI/RBI context), Chapter 3 (System Analysis), Chapter 4 (System Design — Architecture, DFD, ER, Deployment), and Chapter 5 (Implementation).
- **B33 & 09 Test Plan (`tests/sim/test_properties.py`, `tests/sim/test_simulator.py`, `scripts/perf_check.py`):** Added Hypothesis property-based invariant tests (`test_simulator_invariants`), `test_rings_cross_banks`, `test_sim_scale`, and `scripts/perf_check.py` for NFR-01 API latency verification.

### Docker & Performance Verification (2026-12-21)
- Built and started `docker compose up --build -d --wait` (`db`, `api`, `web` all healthy; `http://localhost:8080` returns `200`).
- Loaded `level3_seed42` into PostgreSQL via `api.app.loader --level 3` (`20,000` accounts, `1,152,486` payments, `70` rings).
- `scripts/perf_check.py` caught a >15s timeout on `POST /trace` caused by loading all ORM `PaymentRow` objects up to `as_of` into Python; optimized `api/app/routers/trace.py` to aggregate balances in SQL and query only the hop-by-hop frontier accounts in `(start_ts, cutoff]`.
- Re-ran `scripts/perf_check.py --base-url http://127.0.0.1:8000`: all NFR-01 budgets passed (`GET /health` `0.017s`, `GET /alerts` `0.024s`, `GET /accounts/A000001` `0.032s`, `GET /complaints` `0.015s`, `POST /trace` `0.941s`).
