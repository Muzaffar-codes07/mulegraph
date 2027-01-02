# Project Report Draft: Saharsha

Draft for issue `#89` covering Saharsha's parts of **Chapter 2 (Literature Survey)**, **Chapter 3 (System Analysis)**, **Chapter 4 (System Design)**, and **Chapter 5 (Implementation)**, aligned with [outline-saharsha.md](./outline-saharsha.md) and the `main` codebase (`sim-v2`). Sections awaiting `#45` (college template) or `#85` (demo-laptop speed check) carry explicit `[TBD]` markers instead of guessed figures.

---

## Chapter 2: Literature Survey (Saharsha's Part)

### 2.x UPI Payment Growth and Fraud Patterns

India's Unified Payments Interface (UPI) makes person-to-person (P2P) and person-to-merchant (P2M) bank transfers settle in seconds at zero merchant-discount fee for most retail flows. By NPCI's published UPI Product Statistics, annual UPI volume reached 228.3 billion transactions worth ₹299.7 lakh crore in CY 2025 (average ticket size ₹1,313), rising in FY 2025–26 to 24,162 crore transactions worth ₹314 lakh crore (₹1,300 average) [NPCI UPI Product Statistics; PIB 30 Apr 2026, PRID 2257087]. Monthly volume reached 25.85 billion transactions (₹32.37 lakh crore; average ₹1,252) in December 2026, with P2M accounting for roughly 63% of transaction count and P2P accounting for roughly 71% of transaction value [NPCI Dec 2026; PIB 24 Aug 2026, PRID 2302657].

High instant-settlement throughput compresses scam laundering from days into minutes. In recent Indian cyber-fraud typologies—such as "digital arrest" coercion, fake investment groups, and task/job scams—victims authorize real-time UPI pushes directly to an initial "first-hop" receiver, after which funds are split across multiple downstream accounts and converted to cash via ATM withdrawals before a victim files a complaint. `[Citation needed: RBI Annual Report / I4C cyber-fraud statistics for final chapter text]`.

### 2.x Money Mules in Indian Banking

A **money mule** is a bank account holder whose account receives illicit proceeds and forwards or withdraws them on behalf of a scam syndicate, knowingly or unknowingly. Public banking advisories identify three common recruitment channels in India: (1) **student or young-adult accounts** opened legitimately with modest balances and rented for small commissions; (2) **sold accounts**, where KYC credentials and SIM/UPI handles of ordinary retail holders are transferred to operators; and (3) **dormant or low-activity accounts** reactivated specifically to absorb sudden bursts without triggering long-baseline balance anomalies `[Citation needed: RBI / FIU-IND mule-account advisory circular IDs]`. Because rings distribute Layer-1 and Layer-2 accounts across several banks, no single issuing bank observes the complete multi-hop chain inside its own ledger.

### 2.x Why Synthetic UPI Data Is Needed

Real inter-bank UPI transaction logs cannot be published or pooled across competing banks because of customer privacy, bank secrecy, and statutory restrictions under the Payment and Settlement Systems Act and DPDP rules `[Citation needed: exact statutory section references]`. Public benchmarks such as AMLworld focus on corporate/international wire laundering rather than retail UPI P2P/P2M flows with victim complaint delays and sub-₹500 micro-payments. Developing and stress-testing graph-based detection therefore requires a calibrated synthetic generator whose ground truth records exact stolen-paise flows while matching public NPCI/PIB macro distributions (channel split, ticket sizes, and diurnal timing) closely enough that differences reflect structural graph behaviour rather than unrealistic volume artifacts.

---

## Chapter 3: System Analysis

### 3.1 Existing System and Limitations

Existing bank fraud monitoring relies primarily on single-institution rule engines and per-account statistical thresholds triggered on transaction counts, velocity, or balance drops. This creates three structural blind spots:

1. **Cross-bank fragmentation:** A victim in Bank `A` may send funds to a Layer-1 mule in Bank `C`, which splits transfers to Layer-2 mules in Banks `E` and `F` before ATM cash-out. Each bank sees only inbound or outbound edges touching its own accounts.
2. **Slow post-complaint tracing:** Once a victim reports a scam (often 1–72 hours after payment), investigators trace funds manually across spreadsheets and inter-bank requests while balances are already being withdrawn.
3. **High false-positive overlap with legitimate bursts:** Shopkeepers, festival or housing-society organisers, group bill-splitters, and payday family remitters create rapid many-to-one and one-to-many UPI patterns that resemble mule layering when viewed solely through per-account counts.

### 3.2 Proposed System

MuleGraph addresses these limits with a two-part offline-and-online design:

- **Offline scoring and evaluation pipeline:** Generates 45-day multi-bank UPI datasets (`A`–`H`) across five configurable difficulty levels, builds leakage-free hourly graph snapshots and features, trains and scores three detectors (`mulegraph` GraphSAGE+XGBoost, `per_account` XGBoost, and `rules`), explains top factors via SHAP sentences, traces reported scams (`FIFO` and `proportional`), and logs reproducible experiment JSONs (`results/e1.json`–`e5.json`).
- **Online investigation and replay stack:** Loads one level into PostgreSQL via a memory-bounded idempotent loader and serves a role-gated FastAPI backend (`api/`) and React dashboard (`web/`) supporting alert triage, 2-hop payment graphs, case actions with append-only auditing, interactive Sankey fund tracing with CSV/PDF freeze exports, experiment results comparison, and a live WebSocket replay view.

### 3.3 Stakeholders and User Roles

| Role | Demo user | Permitted actions | Restricted actions |
| --- | --- | --- | --- |
| **Investigator** | `priya` | Log in, inspect daily top-50 alert queue (`GET /alerts`), inspect account profile/2-hop graph/reasons (`GET /accounts/{id}`), record `freeze` / `false_alarm` / `note` (`POST /cases/{id}/action`), view complaints & run traces (`POST /trace`), export freeze CSV/PDF, view results (`GET /results`), run live replay (`WS /ws/replay`). | Cannot read ground-truth reveal (`GET /replay/{day}/reveal` -> `403`), cannot reopen closed cases (`403`), cannot switch active dataset or reset cases (`/admin/*` -> `403`). |
| **Admin** | `admin` | Everything an investigator can do, plus reopen closed cases (`reopen`), toggle post-day ground-truth reveal on Replay (`/replay/{day}/reveal`), switch active dataset level (`POST /admin/dataset`), and reset all cases/audit entries (`POST /admin/reset`). | None within the dashboard; simulator truth remains inaccessible on normal investigation endpoints (`test_no_truth_leak`). |

### 3.4 Functional Requirements Summary

The full specification is tracked under `#105`; the table below summarises the six functional requirement groups.

| Group | Requirement IDs | Scope | Verification |
| --- | --- | --- | --- |
| Simulator | `FR-SIM-01`..`FR-SIM-12` | 20,000 accounts across 8 banks (`45` days), non-negative integer-paise balances, 4+1 personas, innocent look-alikes >= mules, multi-bank scams (`digital_arrest`, `investment`, `job`), levels `1`–`5`, exact taint ledger, complaints (`1–72 h`), NPCI calibration, 200-account toy mode. | `tests/sim/`, Hypothesis property tests |
| ML pipeline | `FR-ML-01`..`FR-ML-08` (`FR-ML-09` P2) | 7-day rolling graphs, causal features (`ts <= t`), GraphSAGE + XGBoost scoring, time+ring split, MLflow tracking, top-5 SHAP explanations. | `tests/features/`, `tests/models/`, `tests/explain/` |
| Alert queue | `FR-AQ-01` | Shared top-50 daily queue skipping already alerted, `FROZEN`, or `FALSE` accounts (`mulegraph/queue.py`). | `tests/queue/` |
| Baselines | `FR-BL-01`..`FR-BL-02` | Hand-crafted rules (`R1`–`R4`) and tuned per-account XGBoost emitting identical `scores.parquet` schema. | `tests/models/test_rules.py`, `test_per_account.py` |
| Tracing | `FR-TR-01`..`FR-TR-06` (`FR-TR-05` dropped) | Forward trace (`<= 4` hops, `<= 7` days, `ts <= reported_at`), FIFO & proportional taint attribution, recoverable freeze list (`min(tainted, balance)`), CSV/PDF export. | `tests/trace/`, `tests/api/test_trace.py` |
| UI & API | `FR-UI-01`..`FR-UI-08` | JWT + bcrypt auth, Alerts, Account 2-hop graph + SHAP reasons, Case actions + audit log, Trace Sankey + Freeze all, Live WS Replay, Results E1–E5, Admin level switch/reset. | `tests/api/`, `web/src/**/*.test.tsx` |

### 3.5 Non-Functional Requirements

| ID | Requirement target | Current status / measurement |
| --- | --- | --- |
| `NFR-01` | Queue & account view `< 1 s` (graph `< 2 s`), trace `< 3 s`, replay at `1 h / 5 s` (`<= 30 msg/s`) without dropped frames. | `[TBD: #85]` demo-laptop benchmark (`scripts/perf_check.py`) not yet run |
| `NFR-02` | Full demo stack runs offline (network disabled). | Verified offline WeasyPrint PDF + local fonts/assets; full checklist pending `[TBD: #82, #85]` |
| `NFR-03` | `docker compose up` reaches usable login screen in `< 2 min` with data preloaded. | `[TBD: #85]` cold-start timing |
| `NFR-04` | Deterministic simulator (`seed`) and reproducible evaluation runs within `±0.01`. | Verified across `sim-v2` determinism tests and identical repeat E1 runs (`#204`) |
| `NFR-05` | `bcrypt` password hashing, `HS256` JWT (`8 h` expiry, secret `>= 32` chars), zero ground-truth leakage outside `eval/` and `results.py`. | Verified by `tests/test_no_truth_leak.py` and `tests/api/test_auth.py` |
| `NFR-06` | Plain-English explanations, INR Indian comma grouping (`rupees()`), usable at `1366 x 768`. | Verified in component tests; final non-team usability pass pending `[TBD: #87]` |
| `NFR-07` | Full pipeline per level finishes `< 60 min` on GPU laptop (and runs on CPU). | `[TBD: timing log from level 3 full run]` |
| `NFR-08` | CI green on every merge; coverage `>= 70%` (`mulegraph/sim`, `features`, `trace`, `queue.py`) and `>= 60%` (`api`). | Measured in `#201`: `mulegraph/sim` **95%**, `api` **96%** |

### 3.6 Feasibility and Constraints

- **Technical feasibility:** Everything runs locally on consumer CPU/GPU laptops using Python `3.11`, FastAPI, PostgreSQL 16, React/Vite, and Docker Compose without paid cloud dependencies.
- **Data & money constraints:** All balances and transfers are **64-bit integer paise** (`1 INR = 100 paise`); simulated timestamps run cleanly across **days 1–45** (`1 June 2026` start, simulated IST with no timezone attached; days `1–24` train, `25–30` validation, `31–45` test).
- **Compliance & isolation:** No real bank PII is processed; `accounts_truth`, `payments_truth`, and `taint_ledger` remain strictly isolated from all feature extractors, models, and normal investigator endpoints.

---

## Chapter 4: System Design (Saharsha's Half)

### 4.x System Architecture

MuleGraph separates heavy batch computation from interactive investigation using Parquet/JSON artifacts as a clean contract boundary:

```mermaid
flowchart LR
    subgraph Offline["Offline Pipeline (Python 3.11)"]
        SIM["mulegraph.sim (Level 1-5)"] --> PQ["Parquet Artifacts (accounts, payments, complaints, *_truth, taint_ledger)"]
        PQ --> FEAT["mulegraph.features & models (GraphSAGE + XGBoost + Baselines + SHAP)"]
        FEAT --> SC["scores.parquet & explanations.parquet"]
        PQ --> EVAL["mulegraph.eval & trace (E1-E5)"]
        SC --> EVAL
        EVAL --> RES["results/e*.json"]
    end

    subgraph Online["Online Demo Stack (Docker Compose)"]
        LOAD["api.app.loader (Streaming CLI)"] --> DB[("PostgreSQL 16 (pgdata)")]
        PQ --> LOAD
        SC --> LOAD
        RES --> LOAD
        DB <--> API["FastAPI Backend (:8000 REST + WS)"]
        API <--> WEB["nginx + React SPA (:8080)"]
    end
```

*Reading:* Offline scripts generate immutable dataset folders (`data/sim/level{L}_seed{S}/`) and experiment summaries (`results/`). `api.app.loader` imports one dataset level into PostgreSQL once, after which FastAPI serves all REST queries and WebSocket replay streams directly from indexed relational tables without touching Parquet files at request time (aside from replay score/payment queries already loaded into DB).

### 4.x Data Flow Diagrams (DFD Level 0 and Level 1)

**Level 0 (Context Diagram):**

```mermaid
flowchart LR
    INV["Investigator (priya)"] -- "Login, filter day/model, Freeze/False/Note, Trace request" --> SYS["MuleGraph System"]
    SYS -- "Top-50 queue, 2-hop graph, SHAP reasons, Sankey, CSV/PDF, Replay" --> INV
    ADM["Admin (admin)"] -- "Switch dataset level, Reset cases, Reopen case, Reveal mules" --> SYS
    SYS -- "Active dataset status, audit confirmation, true-mule overlay" --> ADM
```

**Level 1 (Data & Ground-Truth Isolation Flow):**

```mermaid
flowchart TD
    S["1. Simulator (mulegraph.sim)"] -- "Public: accounts, payments, complaints" --> P["2. Features, Models & Explainer"]
    S -- "Protected: accounts_truth, payments_truth, taint_ledger" --> E["3. Evaluation (mulegraph.eval)"]
    P -- "scores.parquet, explanations.parquet" --> E
    P -- "scores & explanations (top 750/checkpoint)" --> L["4. Idempotent DB Loader"]
    S -- "Public + truth Parquet" --> L
    E -- "results/e*.json" --> L
    L --> DB[("PostgreSQL Tables")]
    DB -- "Public tables + cases + audit_log" --> R1["5. Investigator & Trace Routers"]
    DB -- "accounts_truth, payments_truth, results" --> R2["6. Results & Admin Reveal Router"]
    R1 --> UI["Browser Dashboard"]
    R2 -- "Admin-only reveal & E1-E5 summaries" --> UI
```

*Reading:* Notice the strict trust boundary: `accounts_truth`, `payments_truth`, and `taint_ledger` flow exclusively to `mulegraph/eval/` (offline metrics) and, after DB loading, exclusively to `api/app/routers/results.py` (`/results` and admin-gated `/replay/{day}/reveal`). Regular model training, scoring, alert queue generation, and trace endpoints never touch truth tables.

### 4.x Entity-Relationship (ER) Diagram

The PostgreSQL schema ([api/app/models.py](../../api/app/models.py), Alembic migration `0001_initial_schema.py`) stores multi-level datasets keyed by `level`, investigator case state, append-only audit logs, and protected truth tables:

```mermaid
erDiagram
    DATASETS {
        int level PK
        int seed
        datetime loaded_at
        bool active
        int n_accounts
        int n_payments
        int n_rings
    }
    USERS {
        int id PK
        string username UK
        string name
        string role
        string password_hash
    }
    ACCOUNTS {
        int level PK
        string account_id PK
        string bank_id
        string persona
        datetime opened_at
        bigint initial_balance_paise
    }
    PAYMENTS {
        int level PK
        bigint txn_id PK
        datetime ts
        string src_account
        string dst_account
        bigint amount_paise
        string channel
        string src_bank
        string dst_bank
    }
    SCORES {
        int level PK
        string model PK
        datetime checkpoint_ts PK
        string account_id PK
        float score
    }
    EXPLANATIONS {
        int level PK
        string model PK
        datetime checkpoint_ts PK
        string account_id PK
        jsonb factors
        text text
    }
    COMPLAINTS {
        int level PK
        string complaint_id PK
        string victim_account
        bigint txn_id
        bigint amount_paise
        datetime reported_at
    }
    CASES {
        int case_id PK
        int level UK
        string account_id UK
        string status
        string assigned_to
        text_array notes
        datetime created_at
        datetime updated_at
    }
    AUDIT_LOG {
        int id PK
        int user_id FK
        string username
        string action
        string target
        datetime ts
        jsonb detail
    }
    RESULTS {
        string exp_id PK
        int level
        jsonb body
    }
    ACCOUNTS_TRUTH {
        int level PK
        string account_id PK
        string role
        string ring_id
        datetime recruited_at
        datetime first_scam_in_at
    }
    PAYMENTS_TRUTH {
        int level PK
        bigint txn_id PK
        string scam_case_id
    }

    USERS ||--o{ AUDIT_LOG : writes
    DATASETS ||--o{ ACCOUNTS : contains
    DATASETS ||--o{ PAYMENTS : contains
    DATASETS ||--o{ SCORES : contains
    DATASETS ||--o{ COMPLAINTS : contains
    DATASETS ||--o{ CASES : tracks
```

*Reading:* Every loaded dataset level shares one PostgreSQL database without cross-level key collisions because `accounts`, `payments`, `scores`, `explanations`, `complaints`, and ground-truth rows include `level` in their composite primary key. `cases` holds mutable triage state (`NEW`, `FROZEN`, `FALSE`) uniquely keyed on `(level, account_id)` so re-running the loader preserves investigator decisions.

### 4.x Deployment Diagram

The offline demo packages three containers via [docker-compose.yml](../../docker-compose.yml):

```mermaid
flowchart TB
    HOST["Demo Laptop Browser (localhost:8080)"]
    subgraph Compose["Docker Compose Stack (Offline)"]
        WEB["web container: nginx:alpine (Port 8080 -> 80) Serves static Vite dist"]
        API["api container: python:3.11-slim + WeasyPrint/Pango (Port 8000) Uvicorn FastAPI + WS"]
        DB["db container: postgres:16-alpine (Port 5434 -> 5432)"]
        VOL1[("pgdata volume")]
        VOL2[("./data & ./results (ro bind mounts)")]
    end

    HOST -- "HTTP (:8080)" --> WEB
    HOST -- "REST & WS (:8000, VITE_API_URL)" --> API
    API -- "psycopg3 (:5432)" --> DB
    DB --- VOL1
    API --- VOL2
```

*Reading:* Postgres binds host port `5434` (avoiding collisions with any local PostgreSQL on `5432`) and stores durable state in the `pgdata` volume. The `api` image bundles `libpango-1.0-0`, `libpangoft2-1.0-0`, and `libharfbuzz-subset0` for offline WeasyPrint PDF generation and mounts `./data` and `./results` read-only. The `web` container runs `nginx:alpine` serving the compiled React/Vite bundle with zero external CDN dependencies.

---

## Chapter 5: Implementation (Saharsha's Part)

### 5.x The Payment Simulator

`mulegraph/sim/` simulates a 45-day hourly UPI ecosystem (starting `2026-06-01T00:00:00` simulated IST) across eight banks (`A`–`H`) and `20,000` accounts (`200` accounts over `14` days in `--toy` mode). Each account is assigned one of five regular personas—`student` (25%), `salaried` (35%), `shopkeeper` (15%), `elderly` (15%), and `merchant` (10%)—plus one canonical ATM sink `CASH_{bank}` per bank. Initial balances, family/recurring recipient graphs, and persona-tuned hourly diurnal weights drive daily `P2P`, `P2M`, `SALARY`, `PENSION`, and `ATM_CASHOUT` events. Every transfer checks available funds before debits so no balance ever drops below `0` paise, enforced by Hypothesis property tests across arbitrary seeds and levels.

### 5.x Innocent Look-Alikes and Scam Gangs

To prevent trivial degree or burst heuristics from separating mules from normal users, `mulegraph/sim/lookalikes.py` marks legitimate high-activity accounts with zero stolen money across seven realistic patterns: busy shopkeeper takings, housing-society/festival collections (`₹1,500–₹5,000`), group bill splits (`₹1,000–₹4,000`), payday family bursts (`₹5,000–₹20,000`), wedding/home milestones (`₹10,000–₹30,000`), labour contractors, and college-fee/loan pass-throughs.

Concurrently, `mulegraph/sim/gangs.py` spawns `60–80` rings (`70` rings in `level3_seed42`, `3` rings in toy mode) distributed across train, validation, and test days. Rings execute `digital_arrest`, `investment`, and `job` scams using `student`, `sold`, and `dormant` mule accounts (whose pre-recruitment balances drain gradually over days rather than in a single tell-tale cash-out) and layer stolen funds across multiple banks up to `CASH_{bank}` while respecting a 7-day repeated-pair cap (`MAX_MULE_PAIR_TXNS_7D = 7`) at higher levels.

### 5.x Difficulty Dial (Levels 1 to 5) and Ground-Truth Ledger

Five YAML presets (`configs/sim/level1.yaml`–`level5.yaml`) vary laundering stealth monotonically while keeping account count (`20,000`), bank count (`8`), and overall mule share consistent:

| Level | Camouflage | Median delay (min) | Hops (`min–max`) | Split chunk range (INR) | Mule age (days) |
| --- | --- | --- | --- | --- | --- |
| 1 | `0.00` | `10` | `1–1` | `50,000 – 50,000` | `0 – 7` |
| 2 | `0.25` | `60` | `2–2` | `10,000 – 20,000` | `1 – 30` |
| 3 | `0.50` | `240` | `2–3` | `5,000 – 15,000` | persona default |
| 4 | `0.75` | `720` | `3–3` | `2,000 – 10,000` | `180 – 730` |
| 5 | `1.00` | `2,160` | `3–4` | `1,000 – 5,000` | `365 – 730` |

Whenever a scam payment executes, `TaintLedger` tracks `amount_in_paise`, `amount_out_paise`, and `held_after_paise` per `(scam_case_id, account_id, txn_id)` so stolen money is conserved to the exact paisa, and `complaints.py` emits victim reports `1–72` hours after payment (`~70%` reporting rate).

### 5.x Calibration Against NPCI Statistics

Frozen commit `8b336be` (tagged `sim-v2`) produced `1,334,736` payments on `level3_seed42` (`1,249,104` P2P+P2M, `93.58%`). Evaluation in `notebooks/calibration.ipynb` shows:

| Metric | Simulated (`level3_seed42`) | Published reference | Relative gap | Interpretation |
| --- | --- | --- | --- | --- |
| P2P average ticket size | `₹2,192.09` | `~₹2,494` (derived PIB FY 25–26) | `-12.1%` | Within 20% of real peer UPI scale |
| P2P share `< ₹500` | `48.45%` | `59%` (PIB 30 Apr 2026) | `-17.9%` | Within 20% of real P2P skew |
| P2M average ticket size | `₹1,405.80` | `~₹598` (derived PIB FY 25–26) | `+135.1%` | Heavy merchant tail (`23.00% > ₹2,000`, `14.46% < ₹100`) |
| P2M share `< ₹500` | `51.53%` | `86%` (PIB 30 Apr 2026) | `-40.1%` | Fewer sub-₹500 shop micro-payments in `sim-v2` |
| Overall P2P+P2M ATS | `₹1,870.02` | `₹1,252–₹1,313` (NPCI Dec 2026 / CY 2025) | `+49.4% to +42.4%` | Driven by large-P2M tail (even at `37/63` mix, ATS is `₹1,696.73`) |
| P2P / P2M volume share | `59.04% / 40.96%` | `37% / 63%` (PIB 24 Aug 2026) | `+59.6% / -35.0%` | Deliberate `p2m_share: 0.40` preserves multi-hop P2P graph edges |
| P2P / P2M value share | `69.21% / 30.79%` | `71% / 29%` (PIB 24 Aug 2026) | `-2.5% / +6.2%` | Within 20% on rupee value split |
| Diurnal curve (IST) | `2.97%` night (`00–05`), `8.28%` peak (`19:00`) | Morning `10–13`, evening `17–21:30` (NPCI May 2025) | Shape match | Morning/evening peaks are `14.0x` denser/hr than `00–05` |

### 5.x Database Schema, Migrations, and Loader

The schema is versioned with Alembic (`0001_initial_schema.py`) over SQLAlchemy 2 models (`api/app/models.py`). `api/app/loader.py` imports a dataset idempotently in chunked inserts: (1) folds all payments prior to `WINDOW_DAYS_BEFORE_TEST` (`7` days before day 31) into `accounts.initial_balance_paise` so balances computed over the loaded window stay exact; (2) streams `scores.parquet` row group by row group to retain only the top `750` scores per `(model, checkpoint_ts)` and matching `explanations`; (3) preserves investigator `cases` on reload while resetting derived dataset rows for that `level`; and (4) loads `results/e*.json` into `results`.

### 5.x REST API and Two-Role Authentication

`api/app/main.py` wires eight routers under FastAPI: `auth` (bcrypt password verification with constant-time dummy hash check + `HS256` JWT with `8 h` expiry and enforced `>= 32`-char secret), `alerts` (shared `queue_at` daily top-50 excluding closed/prior-alerted accounts), `accounts` (computed running balance, last 50 payments, SHAP sentence explanations, bounded 2-hop graph up to 300 nodes), `cases` (transactional `freeze`, `false_alarm`, `note`, and admin-only `reopen` writing `audit_log`), `complaints`, `trace` (`POST /trace` FIFO/proportional + WeasyPrint PDF & CSV freeze exports), `admin` (dataset level switching & `POST /admin/reset`), and `results` (stored experiment JSONs plus admin-only `/replay/{day}/reveal`). Test coverage reached **95%** on `mulegraph/sim` and **96%** on `api` (`#83` / `#201`).

### 5.x Live Replay Server and Replay Page

`api/app/replay.py` exposes `WS /ws/replay?day=...&model=...&token=...`. On connect, it loads the selected test day on a background thread (`asyncio.to_thread`) so the event loop stays responsive, streams simulated-minute `clock` frames, capped `payment` frames (`MAX_PAYMENTS_PER_SEC = 30`, tagged with `touches_queue`), and hourly `queue` frames using `mulegraph.queue.alerted_before` + `queue_at`, ending with `end`. Clients send `pause`, `resume`, and `speed` (`0.25–5.0` s/simulated hour) control frames. `web/src/pages/Replay.tsx` pairs controls, a Mantine `Badge` state machine (`idle`, `connecting`, `streaming`, `paused`, `ended`), a live payment ticker (`60` latest rows), hourly queue table, and an admin-only reveal toggle.

### 5.x Offline Demo Packaging

`Makefile` and `docker-compose.yml` provide one-command orchestration (`make pipeline`, `make load LEVEL=3`, `make demo`). All WeasyPrint Pango/HarfBuzz native dependencies are installed at image build time in `api/Dockerfile`, Vite compiles static assets into `nginx:alpine` in `web/Dockerfile`, and all fonts/JS libraries (Mantine, Sigma, Recharts) bundle locally so `make demo` runs cleanly without Internet access.

### 5.x What Went Wrong First

Two performance/memory failures surfaced during API integration and were resolved with targeted fixes and regression tests:

1. **SQLite full-table scan on `/accounts/{id}/graph`:** Using SQL `GROUP BY` on `(src_account, dst_account)` inside `SQLite` without pre-computed `sqlite_stat1` statistics caused the query planner to scan all `~693k` windowed rows per hop instead of using `ix_payments_level_src_ts` and `ix_payments_level_dst_ts`. Dropping `GROUP BY` in `_fetch_frontier_edges` (`api/app/routers/accounts.py`) and aggregating directed edges in Python restored index-only hop queries well under the latency budget.
2. **Memory spike when loading full `scores.parquet`:** Reading the entire `scores.parquet` table into pandas before filtering caused Docker containers with a 2 GB limit to OOM. Switching `_read_top_scores` (`api/app/loader.py`) to iterate one PyArrow row group at a time and trim each checkpoint to `750` rows immediately reduced peak loader memory so full level-3 imports succeed inside Docker.
