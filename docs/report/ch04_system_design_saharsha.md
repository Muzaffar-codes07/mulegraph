# Chapter 4 (Saharsha's Section): System Design — Architecture, Data Flow, ER Schema & Deployment

*Owner: Battula Saharsha — drawn from `03 Architecture`, `06 Protocol and data`, and `11 Engineering diagrams`.*

## 4.1 High-Level Architecture (Two-Half Split)

MuleGraph separates **offline computation** from **online serving**:
1. **Offline Pipeline (`mulegraph/`):** Generates synthetic datasets (`sim/`), builds 7-day graph snapshots and 18 features (`features/`), trains GraphSAGE + XGBoost and baselines (`models/`), precomputes hourly scores and SHAP explanations (`score/`), and runs experiments E1–E5 (`eval/`). Outputs are typed Parquet files and `results/*.json`.
2. **Online Workbench (`api/` + `web/` + `postgres:16`):** An idempotent loader (`api/app/loader.py`) ingests Parquet and JSON outputs into PostgreSQL once. FastAPI serves REST endpoints and the Replay WebSocket to the React + Vite frontend.

## 4.2 Data Flow Diagrams (DFD Level 0 & Level 1)

- **Level 0 (Context):** Investigator / Admin interacts with the MuleGraph Workbench; offline simulator & public AMLworld / NPCI stats feed the analytical pipeline; freeze requests are exported as CSV/PDF.
- **Level 1 (Processes):**
  - `P1 Simulate` → writes `accounts`, `payments`, `complaints` + isolated `*_truth` & `taint_ledger`.
  - `P2 Feature & Score` → reads public tables only; writes `features`, `scores`, `explanations`.
  - `P3 Load` → populates PostgreSQL (`accounts`, `payments`, `complaints`, `scores`, `explanations`, `eval_results`, `users`).
  - `P4 Triage & Trace` → serves `/alerts`, `/accounts/{id}`, `/cases/{id}/*`, `/trace`, `/ws/replay`.
  - `P5 Evaluate` → reads `scores` + `*_truth` + `taint_ledger`; writes `results/e1..e5.json` for `/results`.

## 4.3 Entity-Relationship (ER) Schema (`api/app/models.py`)

Core PostgreSQL tables (migrated via Alembic `0001_initial_schema.py`):
- `datasets` (`id`, `level`, `seed`, `start_ts`, `end_ts`, `n_accounts`, `n_payments`, `n_rings`, `loaded_at`)
- `accounts` (`account_id` PK, `bank_id`, `persona`, `opened_at`, `initial_balance_paise`)
- `payments` (`txn_id` PK, `ts`, `src_account` FK, `dst_account` FK, `amount_paise`, `channel`, `src_bank`, `dst_bank`)
- `complaints` (`complaint_id` PK, `victim_account` FK, `txn_id` FK, `amount_paise`, `reported_at`)
- `scores` (`id` PK, `model`, `checkpoint_ts`, `account_id` FK, `score`)
- `explanations` (`id` PK, `model`, `checkpoint_ts`, `account_id` FK, `factors_json`, `text`)
- `cases` (`case_id` PK, `account_id` FK, `status` [`NEW`/`FROZEN`/`FALSE`], `updated_at`, `updated_by`)
- `audit_log` (`id` PK, `case_id` FK, `actor`, `action`, `note`, `created_at`) — append-only
- `users` (`username` PK, `password_hash`, `role` [`investigator`/`admin`])
- `eval_results` (`experiment_id` PK, `payload_json`)

## 4.4 Deployment Architecture (`docker-compose.yml`)

Three containers on a single Docker network (`make demo`):
- `db` (`postgres:16`, port `5432` internal / `5434` host, persistent volume `pgdata`)
- `api` (`python:3.11-slim` + Uvicorn, port `8000`, mounts `./data` and `./results` read-only)
- `web` (Vite production build served by `nginx:alpine`, port `8080`, proxies `/api` and `/ws` to `api`)
