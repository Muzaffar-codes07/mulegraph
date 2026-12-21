# Chapter 5 (Saharsha's Section): Implementation — Simulator, Backend API, Replay & Docker

*Owner: Battula Saharsha — drawn from `04 TRD`, `06 Protocol and data`, and `docs/report-notes/saharsha.md`.*

## 5.1 Agent-Based UPI Payment Simulator (`mulegraph/sim/`)

- **Population & Banks (`banks.py`, `personas.py`):** Assigns 20,000 accounts across 8 fictional banks (`A`–`H`) with per-bank `CASH_*` sinks, opening balances, family links, and persona shares (student 25%, salaried 35%, shopkeeper 15%, elderly 15%, merchant 10%) modulated by a 24-hour IST diurnal curve.
- **Innocent Look-Alikes (`lookalikes.py`):** Generates shopkeeper supplier forwarding, festival/society collections, group bill splits, and salary-day family bursts (`>=` mule count) to prevent trivial velocity/fan-in separation.
- **Gangs & Difficulty Dial (`gangs.py`, `config.py`, `configs/sim/level1..5.yaml`):** Simulates digital-arrest, investment, and job scams across 60–80 multi-bank rings (Train/Test split) with 5 difficulty levels varying camouflage (`0%`→`100%`), forwarding delay (`10m`→`36h`), hops (`1`→`3–4`), split sizes (`₹50,000`→`<₹5,000`), and mule account age (`<7d`→`>1y`).
- **Exact-Paisa Taint Ledger (`ledger.py`):** Tracks `clean_avail = balance - tainted_total` per account so normal life never spends tainted funds and every scam case satisfies `total_stolen == sum(held_in_accounts) + cashed_out` to the exact paisa.
- **Performance:** Batched NumPy + list construction builds ~1.15M payments (45 days, 20k accounts) in ~14 seconds on CPU.

## 5.2 Data Contracts & Truth Isolation (`mulegraph/io.py`, `mulegraph/truth.py`)

- Enforces PyArrow schemas for all public Parquet files (`accounts`, `payments`, `complaints`) and isolated truth files (`accounts_truth`, `payments_truth`, `taint_ledger`).
- Verified by `tests/test_io.py`, `tests/test_truth.py`, and `tests/test_no_truth_leak.py`.

## 5.3 FastAPI Backend, Auth, Loader & Trace Adapter (`api/`)

- **Loader (`api/app/loader.py`):** Idempotently loads `data/sim/level{L}_seed{S}/`, `scores.parquet`, `explanations.parquet`, and `results/*.json` into PostgreSQL.
- **Auth & RBAC (`api/app/auth.py`, `routers/auth.py`):** bcrypt-hashed passwords and 8-hour JWT tokens (`investigator` vs `admin` dependencies).
- **Workbench Endpoints:** `/alerts` (top-50 daily queue), `/accounts/{id}` (profile, recent payments, 2-hop graph), `/cases/{id}/freeze|false|note` (transactional update + append-only `audit_log`), `/complaints`, `/trace` (dynamic adapter for `mulegraph.trace.trace` + CSV/PDF export), `/results` (only router allowed to touch eval/truth), and `/admin` (level switch & case reset).

## 5.4 End-to-End Replay (`api/app/replay.py`, `web/src/pages/Replay.tsx`)

- **WebSocket Server:** Streams `clock`, `payment`, `queue` (via `mulegraph.queue.queue_at`), and `end` messages for a selected test day, supporting `pause`, `resume`, `speed`, and `stop` client commands.
- **React Page:** Provides day/speed selectors, playback controls, live payment ticker, top-50 queue table, and an admin-only post-completion ground-truth reveal toggle.
