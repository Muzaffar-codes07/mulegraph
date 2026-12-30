# Report outline: Saharsha

Chapter 3, Saharsha's half of chapter 4 (architecture, data flow, ER, deployment), and Saharsha's parts of chapters 2 and 5.

- Section order and numbers may change when the college template arrives (#45).
- Every number comes from `results/`, `data/sim/level*_seed42/meta.json`, CI, or `#68` (`NPCI` comparison). Until a run is final, the draft leaves a gap, not a guess.
- Bhanu draws the UML diagrams in chapter 4 (use case, class, sequence, activity, state, user flow).

## Chapter 2: Literature survey, Saharsha's part

Muzaffar covers GNNs, AMLworld, and tracing. Bhanu covers explainability and existing tools.

| Section | What it says | Start from |
| --- | --- | --- |
| UPI payment growth and fraud patterns | How instant P2P/P2M settlement turns mule chains into a minute-scale problem across digital arrest, investment, and job scams. | NPCI UPI Product Statistics, RBI Annual Report fraud data |
| Money mules in Indian banking | What RBI and FIU-IND advisories describe about rented, student, and dormant accounts used for rapid layering across banks. | RBI circulars / mule-account advisories (public sources only) |
| Why synthetic UPI data is needed | Why real bank customer logs cannot be published or shared across banks, and how public statistics guide realistic calibration. | NPCI published monthly volume and ticket-size distributions (#68) |

## Chapter 3: System analysis (about 5 pages)

| Section | What it says | Numbers from |
| --- | --- | --- |
| 3.1 Existing system and limitations | Today each bank checks its own accounts with fixed rules and sees only its slice of a cross-bank mule ring after money leaves. | none |
| 3.2 Proposed system | An offline graph-plus-tabular scoring and tracing pipeline paired with a role-gated investigation dashboard and replay view. | #106 |
| 3.3 Stakeholders and user roles | What an `investigator` can do (queue, account graph, case actions, trace, PDF export, results) versus an `admin` (reveal mules, switch level, reset cases). | #103, #33 |
| 3.4 Functional requirements | Summary table of the simulator (`FR-SIM`), ML pipeline (`FR-ML`), alert queue (`FR-AQ`), baselines (`FR-BL`), tracing (`FR-TR`), and UI/API (`FR-UI`) requirements. | #105 |
| 3.5 Non-functional requirements | Latency budgets (`< 1 s` queue, `< 2 s` graph, `< 3 s` trace, 30 msg/s replay), cold-start time (`< 2 min`), offline operation, and ground-truth isolation (`NFR-01`..`NFR-05`). | #105, `scripts/perf_check.py` |
| 3.6 Feasibility and constraints | Runs on CPU/laptop hardware (`40–60` min budget for level 3), uses simulated and public data only, and keeps integer paise and timezone-free IST timestamps. | #106, `AGENTS.md` |

## Chapter 4: System design, Saharsha's half

Bhanu covers use case, class, sequence, activity, state, and user flow diagrams. Each section below has one diagram and a short reading of it.

| Section | What it says |
| --- | --- |
| 4.x System architecture | Two-half design: offline Python pipeline writing Parquet/JSON, and online Docker Compose stack (`db`, `api`, `web`) joined by one idempotent loader. |
| 4.x Data flow diagrams (DFD Level 0 and Level 1) | Level 0 shows investigator/admin inputs and outputs; Level 1 traces simulated data → features/scores/explanations → loader → PostgreSQL → REST/WebSocket API → browser, marking where `accounts_truth` and `payments_truth` stop. |
| 4.x Entity-Relationship (ER) diagram | All PostgreSQL tables (`datasets`, `users`, `accounts`, `payments`, `scores`, `explanations`, `complaints`, `cases`, `audit_log`, `results`) plus the restricted `accounts_truth` and `payments_truth` tables, primary/foreign keys, and indexes. |
| 4.x Deployment diagram | Three Docker Compose containers (`postgres:16-alpine` with `pgdata`, `python:3.11-slim` API mounting `./data` and `./results`, `nginx:alpine` serving the Vite build) and the ports/env configuration for offline demo execution. |

## Chapter 5: Implementation, Saharsha's part (about 4 of 12 pages)

Muzaffar covers features, graph model, queue, and tracing. Bhanu covers the web app, baselines, and plain-sentence reasons.

| Section | What it says |
| --- | --- |
| The payment simulator | Hour-clock simulation over 45 days (days 1–24 train, 25–30 validation, 31–45 test) with eight banks (`A`–`H`), five personas plus cash sinks, daily habits, and non-negative integer-paise balances. |
| Innocent look-alikes and scam gangs | Look-alike bursts (shopkeepers, festival/society collections, bill splits, salary bursts) alongside digital-arrest, investment, and job scams recruiting student, sold, and dormant mules across banks. |
| Difficulty dial (levels 1 to 5) and ground-truth ledger | Five YAML configs (`level1.yaml`–`level5.yaml`) scaling camouflage, first-hop and later-hop forwarding delays, hop count, split sizes, and account age while keeping ~315 active mules; exact taint conservation ledger and victim complaints. |
| Calibration against NPCI statistics | Comparison of simulated payment volumes, ticket sizes, and channel mix against published NPCI UPI figures (numbers filled in from `#68`). |
| Database schema, migrations, and loader | SQLAlchemy 2 + Alembic schema (`0001_initial_schema.py`) and idempotent streaming loader carrying pre-window balances forward, streaming top-750 scores per checkpoint under 2 GB RAM, and keeping investigator `cases` intact on reload. |
| REST API and two-role authentication | FastAPI endpoints for JWT/bcrypt login (`auth`), daily alert queue (`alerts`), 2-hop account graphs (`accounts`), transactional case actions and audit log (`cases`), complaints (`complaints`), tracing/PDF export (`trace`), admin controls (`admin`), and ground-truth-isolated `results`/reveal (`results`). |
| Live replay server and Replay page | WebSocket `WS /ws/replay` streaming simulated-minute clock ticks, rate-capped payments (`<= 30/s`), hourly queue snapshots, pause/resume/speed controls, and the admin reveal toggle on the Replay UI page. |
| Offline demo packaging | Docker Compose setup (`make load`, `make demo`), WeasyPrint system dependencies, and startup checks ensuring everything runs with Wi-Fi off. |
| What went wrong first | Real fixes from simulator/API notes: SQLite scanning all ~693k payments on `/graph` without `ANALYZE` until `GROUP BY` was dropped, and streaming `scores.parquet` by Arrow row group to fit Docker's 2 GB memory limit. |
