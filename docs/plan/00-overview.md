# MuleGraph technical documentation

> Copied from the planning document on 22 December 2026. For current tasks and status, use the GitHub issues. Known corrections are in [README.md](README.md).

Dec 15, 2026 · Md Muzaffar

MuleGraph is built from these ten tabs. Read 01 to 06 once to understand the system, then work from your own tab under 10 and the backlog in 08. The companion doc "MuleGraph requirements and project plan" holds the one-page view: features, risks, metrics, schedule and demo script.

## Documents

| Tab | What it answers | Main reader |
| --- | --- | --- |
| 01 PRD | What we build, for whom, and how we know it worked | Everyone, the guide |
| 02 SRS | Every requirement with an ID, priority and how it is verified | Everyone |
| 03 Architecture | The components, who owns each, and how they connect | Everyone |
| 04 TRD | How each part works inside: simulator, features, model, alerts, tracing, experiments | Muzaffar, Saharsha |
| 05 Flows | Step by step: offline pipeline, triage, trace, replay, login | Saharsha, Bhanu |
| 06 Protocol and data | File schemas, database tables, REST API, WebSocket messages | Everyone |
| 07 Repo setup | Folder layout, tools and versions, setup commands, CI | Everyone, day 1 |
| 08 Schedule and backlog | Week-by-week work items with owners, dependencies and "done when" | Everyone, every week |
| 09 Test plan | What is tested, how, and the demo rehearsal checklist | Everyone |
| 10 Owner build plans | One build plan per person: tasks, files, handoffs, report chapters | Each owner |
| 11 Engineering diagrams | Architecture, DFD levels 0 and 1, UML use case, class, sequence, activity and deployment, ER diagram, model architecture, user flow | Saharsha + Bhanu (report chapter 4) |

## Team

| Person | Role | Owns | Learning goal | GPU |
| --- | --- | --- | --- | --- |
| Md Muzaffar | ML and algorithms | Feature builder, GraphSAGE + XGBoost, SHAP explanations, hourly scoring, tracing algorithm, experiments E1–E5, MLflow | Deep tech: graph neural networks, graph algorithms | Yes |
| Battula Saharsha | Simulator and backend | Simulator engine, data contracts, PostgreSQL schema and loader, FastAPI, login, case actions and audit, trace endpoint, replay (server and React page), Docker Compose | Full stack | No |
| Bhanu Teja Gupta Vuppu | Dashboard and baselines | React app (login, alert queue, account view, trace view, Results page), rules and per-account XGBoost baselines, "why flagged" templates, demo script, UI consistency | Full stack and some ML | Yes |

Shared by all three: the week-1 data contracts, a weekly integration day (Sunday), interim-review slides, and assembling the report.

## Key dates

| Date | What happens |
| --- | --- |
| Dec 15, 2026 | Build starts; repo, data contracts and environments set up |
| Dec 21, 2026 | Toy dataset (200 accounts, 1 gang) and contracts frozen |
| Jan 4, 2027 | Simulator v1 complete; first model trained on it |
| Jan 11, 2027 | End-to-end skeleton: simulated data → scores → database → API → alert queue in the browser |
| Jan 12, 2027 | Report writing starts (each person writes their own chapters) |
| Jan 25, 2027 | Simulator v2 (difficulty dial, look-alikes) frozen; all final datasets generated |
| Feb 1, 2027 | Feature freeze: anything unfinished is cut |
| Feb 8, 2027 | All experiment numbers final; Results page filled |
| Feb 22, 2027 | Report and slides final; dry runs done; backup video recorded |
| Feb 26, 2027 | Final review: demo, presentation, report (date to be confirmed) |

Interim reviews are verbal progress and slides; their dates are not yet known. From 11 Jan the skeleton can always be shown if a demo is asked for.

## Decisions that differ from the original plan

The submitted abstract fixes the simulator, AMLworld, GraphSAGE + XGBoost, the dashboard with reasons, and the comparison with per-account checking. Everything below goes beyond it or makes it precise; none of it contradicts it.

| Decision | Abstract said | Now | Why |
| --- | --- | --- | --- |
| Money tracing | Not mentioned | Trace a complaint forward to a freeze list with recoverable amounts | The most novel part; uses the simulator's exact ground truth |
| Simulator realism | "Known mule patterns" | Agent-based people, gangs that recruit mules, innocent look-alikes, difficulty dial 1–5 | Stops the model from learning a script; makes results believable |
| Data view | Not specified | Central view (all banks), plus a blind-spot experiment with per-bank views | Shows why cross-bank sharing matters |
| Dashboard | Shows chain and reasons | Also case actions, audit trail, replay mode, Results page | An investigator workbench, not a static page |
| Scoring | Not specified | Precomputed at hourly checkpoints; replay plays them back | Fast, offline, cannot fail during the demo |
| AMLworld | Second dataset | HI-Small only, Results page only (not in the workbench) | It has no personas, complaints or taint ledger |
| Baselines | "Checking accounts one by one" | Two baselines: rule checks and per-account XGBoost | Separates "is it the graph?" from "is it ML?" |
| Main metric | Not specified | Mules caught within 24 hours at 50 alerts a day | Rewards catching mules before the money vanishes |

## Conventions

| Topic | Rule |
| --- | --- |
| Money | Integer paise (int64) in files and the database; shown as rupees with Indian grouping in the UI (₹3,40,000) |
| Time | Simulated time is a naive IST datetime starting 2026-06-01 00:00; scoring checkpoints fall on the hour |
| IDs | Accounts `A000123`; payments integer `txn_id`; banks `A` to `H` shown as "Bank A"; rings `R001`; scam cases `S0001`; complaints `C0001`; cases integer `case_id` |
| Ground truth | Lives only in `*_truth` files and tables and `taint_ledger`. Only `mulegraph/eval/` and the API's `results` router may read them; a test enforces this |
| Seeds | Every script takes `--seed` (default 42) and `--level` (1–5). Dataset folders are named `data/sim/level3_seed42/` |
| Python | 3.11; package `mulegraph`; type hints on public functions; ruff for lint and format; pytest |
| TypeScript | Strict mode; ESLint + Prettier; Vitest; API types generated from FastAPI's OpenAPI schema |
| Branches | `main` is protected. Work on `<name>/<topic>` (e.g. `saharsha/sim-gangs`); one other member reviews each pull request; squash merge |
| Commits | Prefix `feat:`, `fix:`, `test:`, `docs:` or `chore:`, imperative mood; each person commits their own work |
| Wording | Plain English in the UI and slides; fictional bank names only; no real people or real bank data |
| Report notes | Each person adds a short weekly entry to `docs/report-notes/<name>.md`: what was built, what failed, screenshots |

## Open questions

- [ ] Exact final review date, and the interim review dates.
- [ ] Guide's name and designation (blank on the abstract).
- [ ] College report template: chapter order, fonts, required UML diagrams.
- [ ] Which laptop runs the demo (16 GB RAM recommended).
- [ ] Whether the team accepts the calls marked in the design doc: replay owned end to end by Saharsha, about 20k accounts, 7-day look-back, 4 hops, report chapter owners.
