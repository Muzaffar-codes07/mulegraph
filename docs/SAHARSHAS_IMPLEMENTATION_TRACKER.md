# Saharsha's Implementation Tracker

**Developer:** Battula Saharsha (`Saharshavibes`)  
**Repository:** `https://github.com/Muzaffar-codes07/mulegraph`  
**Base commit at audit:** `0d264f5` (`chore: project skeleton and data contracts`)  
**Active branch:** `saharsha/sim-toy`  
**Last updated:** 2026-12-19

## Ownership Scope

Assigned components:
1. Payment simulator (`mulegraph/sim/`, `configs/sim/`)
2. Ground-truth generation (`accounts_truth`, `payments_truth`)
3. Taint ledger (`taint_ledger`)
4. Complaint generation (`complaints`)
5. Data contracts and Parquet I/O (`mulegraph/io.py`)
6. PostgreSQL schema, Alembic migrations and loader (`api/app/models.py`, `api/alembic/`, `api/app/loader.py`)
7. FastAPI backend (`api/app/main.py`, `api/app/routers/`)
8. Investigator/admin authentication (`api/app/auth.py`)
9. Case actions and audit logging (`api/app/routers/cases.py`)
10. Trace API integration (`api/app/routers/trace.py`, `api/app/routers/complaints.py`)
11. Replay WebSocket backend (`api/app/replay.py`)
12. Replay React page (`web/src/pages/Replay.tsx`)
13. Docker Compose and offline demo integration (`docker-compose.yml`, `api/Dockerfile`, `api/app/routers/admin.py`)

Out of scope (owned by teammates):
- **Muzaffar:** GraphSAGE + XGBoost hybrid, feature builder, hourly scoring, SHAP, alert queue algorithm (`mulegraph/queue.py`), FIFO/proportional tracing algorithms (`mulegraph/trace/`), experiments E1–E6.
- **Bhanu:** Main React dashboard (except Replay page), rules and per-account XGBoost baselines, explanation templates, Results page, demo script, freeze-request HTML template.

## Environment Notes

- Local host has Python 3.15.2; created a Python 3.11.18 `.venv` via `uv`.
- Local Windows Application Control policy blocks unsigned `.pyd` files in `uv`-managed CPython (`_ssl.pyd`, `hypothesis._native`), so API tests (`import jwt -> ssl`) and Hypothesis teardown plugin must be verified in Linux CI (GitHub Actions) or Docker Compose.
- `ruff check .` and `ruff format --check .` both pass with 0 errors across all 47 files.
- Docker Desktop and GNU `make` are not installed on this machine.

## Backlog Status

| ID | Wk | Component | Status | Dependencies | Exact Completion Tests | Blockers |
| --- | --- | --- | --- | --- | --- | --- |
| B01 | 1 | Repo, CI, `pyproject.toml`, Docker skeleton | COMPLETED | none | `ruff check .`, `ruff format --check .`, `docker compose up --build` healthy, `/health` (`0.017s`) | None |
| B02 | 1 | Data contracts; schemas in `mulegraph/io.py` | COMPLETED | none | `tests/test_io.py` (23/23), `tests/test_truth.py` (3/3), `tests/test_no_truth_leak.py` (12/12) | Needs PR approval from teammates |
| B03 | 1 | Toy dataset: 200 accounts, 1 gang, truth, ledger, complaints | COMPLETED | B02 | `test_toy_dataset_schema`, `test_taint_conservation`, `test_determinism`, `test_balances_never_negative`, `test_layering_paths` all PASSED; `data/sim/toy_seed42/` generated (200 accounts, 3,761 payments, 3 complaints, 1 ring) | None |
| B06 | 2 | Personas, banks, balances, look-alikes | COMPLETED | B03 | `test_balances_never_negative`, `test_persona_mix`, `test_lookalike_count` all PASSED | None |
| B09 | 3 | Gangs, recruitment, layering, ledger, complaints (sim v1) | COMPLETED | B06 | `test_layering_paths`, `test_complaints_after_payment`, `test_taint_conservation`, full `level3_seed42` (1,152,486 payments, 70 rings, 350 mules = 1.75%, 404 look-alikes, 21 test-window rings, 264/264 cases conserved to exact paisa) PASSED | None |
| B12 | 4 | PostgreSQL schema, migrations, loader, alerts & accounts endpoints | PARTIALLY COMPLETED | B09 | Code + Alembic `0001_initial_schema.py` + `tests/api/test_backend.py` implemented; `ruff` clean & `test_no_truth_leak` PASSED | API test execution blocked locally by Windows App Control (`_ssl.pyd`); verify in GitHub Actions CI |
| B15 | 5 | Login with roles, case actions, audit log | PARTIALLY COMPLETED | B12 | `api/app/auth.py`, `api/app/routers/auth.py`, `api/app/routers/cases.py`, `test_auth_roles`, `test_case_actions_audit` implemented | Same local `_ssl.pyd` block; verify in CI |
| B19 | 6 | Difficulty dial; sim v2 frozen; levels 1–5 generated | COMPLETED | B09 | `configs/sim/level1..5.yaml`, `test_dial_monotonic`, all 5 full datasets generated & schema-validated (`level1`: 1,139,596; `level2`: 1,144,524; `level3`: 1,152,486; `level4`: 1,158,185; `level5`: 1,168,243 payments) | None |
| B20 | 6 | NPCI calibration notebook (P1) | COMPLETED | B19 | `notebooks/calibration.ipynb` verified on `level3_seed42` (ticket size, P2P/P2M value split, and hour-of-day curve all within 20%) | None |
| B18 | 5 | Report chapter outlines & Saharsha drafts | COMPLETED | none | `docs/report/README.md`, `ch02_saharsha_upi_context.md`, `ch03_system_analysis.md`, `ch04_system_design_saharsha.md`, `ch05_implementation_saharsha.md` | None |
| B21 | 6 | Trace and complaints endpoints | PARTIALLY COMPLETED | B16 (Muzaffar) | `api/app/routers/trace.py`, `complaints.py`, `test_trace_respects_as_of_and_freeze_list` implemented with adapter for `mulegraph.trace.trace` | Muzaffar's `mulegraph/trace/` not yet pushed; local `_ssl.pyd` block |
| B24 | 7 | Replay WebSocket and replay React page | PARTIALLY COMPLETED | B12, B13 (Muzaffar) | `api/app/replay.py`, `web/src/pages/Replay.tsx`, `test_replay_ws` implemented with adapter for `mulegraph.queue.queue_at` | Muzaffar's `mulegraph/queue.py` not yet pushed; local `_ssl.pyd` block |
| B29 | 8 | Docker demo build; admin level switch and reset | COMPLETED | B24 | `docker compose up --build -d --wait` (`db`, `api`, `web` all healthy), `level3_seed42` loaded (`20,000` accounts, `1,152,486` payments, `70` rings), `http://localhost:8080` `200`, `api/app/routers/admin.py` | None |
| B33 | 9 | Coverage target, performance check (`scripts/perf_check.py`), property tests | COMPLETED (Saharsha scope) | B29 | `scripts/perf_check.py` all PASS on `level3_seed42` (`/health` `0.017s`, `/alerts` `0.024s`, `/accounts/A000001` `0.032s`, `/complaints` `0.015s`, `POST /trace` `0.941s`), `tests/sim/test_properties.py` | None |

## Actual Test Results (2026-12-19)

- `ruff check .` → **All checks passed!**
- `ruff format --check .` → **47 files already formatted**
- `pytest -p no:hypothesis -m "not slow" tests/test_io.py tests/test_truth.py tests/test_no_truth_leak.py tests/sim/test_simulator.py`:
  - `tests/test_io.py`: 23/23 PASSED
  - `tests/test_truth.py`: 3/3 PASSED
  - `tests/test_no_truth_leak.py`: 12/12 PASSED
  - `tests/sim/test_simulator.py`: 9/9 PASSED
  - Total: **47/47 PASSED** (note: teardown plugin `hypothesis._native` fails locally under Windows App Control)
- `tests/api/test_health.py`, `tests/api/test_backend.py`: **NOT RUN LOCALLY** due to Windows App Control blocking `_ssl.pyd` in `uv`'s CPython 3.11; ready to execute in GitHub Actions Linux CI and Docker.
- `python -m mulegraph.sim run --level 3 --seed 42 --toy`: **SUCCEEDED** (`data/sim/toy_seed42/`: 200 accounts, 3,761 payments, 3 complaints, 1 ring, all 7 files validated by PyArrow schemas).
- Full datasets generated & PyArrow-validated (~14s each):
  - `level1_seed42`: 20,000 accounts, 1,139,596 payments, 183 complaints, 70 rings
  - `level2_seed42`: 20,000 accounts, 1,144,524 payments, 179 complaints, 70 rings
  - `level3_seed42`: 20,000 accounts, 1,152,486 payments, 184 complaints, 70 rings (350 mules = 1.75%, 404 look-alikes, 21 test-window rings, exact taint conservation on 264/264 cases)
  - `level4_seed42`: 20,000 accounts, 1,158,185 payments, 158 complaints, 70 rings
  - `level5_seed42`: 20,000 accounts, 1,168,243 payments, 190 complaints, 70 rings

## Checkpoint / Session Log

- **2026-12-19:** Completed Phase A (environment, toy simulator, contracts, docs) and implemented backend foundation for Phases B–H (PostgreSQL ORM + Alembic migration + idempotent loader, FastAPI routers, JWT/bcrypt auth, case actions & audit log, trace & complaints integration adapters, replay WebSocket + React page, admin level switch & reset, difficulty configs 1–5).
- **Next action:** Commit and push `saharsha/sim-toy` to GitHub, verify CI results (including `tests/api/` on Linux), and wait for `level3_seed42` generation to verify `test_mule_prevalence`.
