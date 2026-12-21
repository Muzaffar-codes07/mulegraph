# Chapter 3: System Analysis

*Owner: Battula Saharsha — drawn from `01 PRD` and `02 SRS`.*

## 3.1 Problem Definition & Objectives

Payment scams in India (digital arrest, fake investment, fake job) launder stolen funds through networks of money-mule accounts across multiple banks before cashing out. Traditional per-account or single-bank rule engines miss multi-hop cross-bank chains and trigger false positives on legitimate high-turnover accounts.

**Objectives:**
1. Simulate a realistic, deterministic UPI-style payment network with exact integer-paise ground truth (`taint_ledger`).
2. Detect mule networks using GraphSAGE + XGBoost and compare fairly against rule-based and per-account XGBoost baselines.
3. Trace reported complaints forward in time to produce an actionable freeze list with recoverable amounts.
4. Provide an offline-capable investigator workbench (Alert Queue, Account View, Trace View, Replay Mode, Results Page).

## 3.2 User Roles & Functional Requirements

| Role | Responsibilities |
| --- | --- |
| **Investigator** | Reviews daily top-50 alert queue, inspects 2-hop payment graphs and plain-English SHAP reasons, freezes accounts or marks false alarms with notes, traces complaints to freeze lists, exports freeze requests. |
| **Admin** | All investigator actions plus switching loaded difficulty levels (1–5), resetting case state for demos, running replay, and viewing ground-truth evaluation results. |
| **Evaluator** | Reviews measured benchmark results (E1–E5) on the Results page, including failure modes. |

### Functional Requirements Summary (02 SRS)
- **Simulator (`FR-SIM-01`..`FR-SIM-12`):** ~20,000 accounts across 6–8 banks, 45 days, ~1.15M payments; non-negative balances; 4 human personas + merchants; innocent look-alikes `>=` mules; 1.5–2% mules across 60–80 rings; 5-level difficulty dial; strict truth isolation & taint conservation; 1–72 h complaint delay; deterministic seeding; 200-account toy dataset; NPCI calibration (`FR-SIM-11`).
- **ML & Baselines (`FR-ML-01`..`08`, `FR-BL-01`..`02`):** 7-day look-back hourly snapshots, 18 leak-free features, GraphSAGE + XGBoost hybrid, ring-disjoint train/test split, MLflow tracking, SHAP top-5 plain-English reasons, rules & per-account XGBoost baselines.
- **Alert Queue & Tracing (`FR-AQ-01`, `FR-TR-01`..`06`):** Running top-50 daily queue; forward trace up to 4 hops / 7 days before `reported_at`; FIFO (P0) & proportional (P1) taint rules; freeze list with `recoverable = min(tainted_held, balance)`; CSV/PDF export.
- **UI & Replay (`FR-UI-01`..`08`):** Role-based JWT auth, case actions with atomic `audit_log`, WebSocket replay with hidden ground truth until reveal, Results page for E1–E5.

## 3.3 Non-Functional Requirements (`NFR-01`..`NFR-08`)

- **Latency (`NFR-01`):** Alert queue and account view `< 1 s`; trace `< 3 s`; replay smooth at 1 simulated hour per 5 s.
- **Offline Operation (`NFR-02`, `NFR-03`):** Full demo runs offline via Docker Compose (`db`, `api`, `web`) starting in `< 2 min`.
- **Reproducibility (`NFR-04`):** Fixed seeds produce byte-identical Parquet files and metrics within `±0.01`.
- **Security & Isolation (`NFR-05`):** bcrypt password hashes, 8-hour JWT expiry, and automated CI check (`test_no_truth_leak.py`) preventing ground-truth leakage into investigator endpoints or ML features.
- **Usability & Quality (`NFR-06`..`NFR-08`):** Plain-English UI, INR Indian grouping (`₹3,40,000`) at `1366 × 768`, `>= 70%` Python line coverage on core modules, green CI on every merge.

## 3.4 Feasibility & Constraints

- **Data Constraint:** Real UPI/NPCI transaction data is private; MuleGraph uses synthetic NPCI-calibrated data plus public AMLworld HI-Small (Results page only).
- **Hardware Constraint:** Offline pipeline fits on a single laptop (CPU simulation in ~15 s per 45-day dataset; 20k-node GraphSAGE trains on GPU or CPU). Online demo pre-loads scored Parquet files into PostgreSQL so no live ML training occurs during the demo.
