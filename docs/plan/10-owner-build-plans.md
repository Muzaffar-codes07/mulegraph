# 10 Owner build plans

> Copied from the planning document on 22 December 2026. For current tasks and status, use the GitHub issues. Known corrections are in [README.md](README.md).

One sub-tab per person: what you own, what to learn first, the exact interfaces you produce and consume, your week-by-week tasks with the test that proves each one done, and the report chapters you write. The backlog IDs (B01–B39) match 08 Schedule and backlog. If your plan and another tab disagree, the 06 Protocol and data tab wins for data shapes and the 04 TRD tab wins for algorithms; fix your plan, not the contract, unless all three agree.

| Person | Owns | Main deliverable at the demo |
| --- | --- | --- |
| Muzaffar | Features, GraphSAGE + XGBoost, SHAP, scoring, alert queue rule, money tracing, experiments E1–E6 | The numbers on the Results page and the trace behind every freeze list |
| Saharsha | Simulator, taint ledger, complaints, PostgreSQL, FastAPI, login and audit, replay (server and page), Docker | A dataset per level and an API the app runs on, offline |
| Bhanu | React app, rules and per-account baselines, reason templates, export, Results page, test plan, demo script | Every screen the reviewers see |

## Handoff calendar

A handoff is done when the receiver has run it on their machine, not when it is pushed.

| By | From → to | What | Where |
| --- | --- | --- | --- |
| Sun 20 Dec | All | Data contracts signed off (B02) | `mulegraph/io.py`, 06 Protocol and data |
| Sun 20 Dec | Saharsha → Muzaffar, Bhanu | Toy dataset, seed 42 | `data/sim/toy_seed42/` via `make toy` |
| Sun 20 Dec | Muzaffar → Bhanu | `account_features()` and the `BaseScorer` protocol | `mulegraph/features/`, `mulegraph/models/base.py` |
| Sun 27 Dec | Bhanu → Saharsha | JSON fixtures for every screen, so the API returns the same shapes | `web/src/api/fixtures/` |
| Sun 3 Jan | Saharsha → Muzaffar | Simulator v1, level 3 | `data/sim/level3_seed42/` |
| Sun 10 Jan | Muzaffar → Saharsha | Scores and explanations for all three models | `scores.parquet`, `explanations.parquet` beside the dataset |
| Sun 10 Jan | Saharsha → Bhanu | API on :8000 with `/openapi.json` | `docker compose up` |
| Sun 17 Jan | Muzaffar → Saharsha | `trace()` with FIFO, tested on the toy case | `mulegraph/trace/` |
| Sun 24 Jan | Saharsha → Muzaffar | Simulator v2 frozen, levels 1–5 | `data/sim/level{1..5}_seed42/` |
| Sun 24 Jan | Muzaffar → Bhanu | `results/e1.json` and its schema | `results/` |
| Sun 7 Feb | Muzaffar → Bhanu | Every results JSON (E2–E5) | `results/` |
| Sun 14 Feb | All | Report chapter drafts | `docs/report/` |

## Report chapters

| Chapter | Owner | Draws on |
| --- | --- | --- |
| 1 Introduction | Muzaffar | 01 PRD |
| 2 Literature survey | All: Muzaffar GNNs and AMLworld; Saharsha UPI fraud, NPCI and RBI context; Bhanu explainability and existing tools | Reading lists in each sub-tab |
| 3 System analysis | Saharsha | 01 PRD, 02 SRS |
| 4 System design | Saharsha (architecture, DFD, ER, deployment) + Bhanu (use case, class, sequence, activity, state, user flow) | 03 Architecture, 11 Engineering diagrams |
| 5 Implementation | Each person, their own parts | 04 TRD, your code |
| 6 Testing | Bhanu | 09 Test plan, CI history |
| 7 Results | Muzaffar | `results/*.json`, MLflow |
| 8 Conclusion and future scope | Muzaffar | Everyone's report notes |
| References, appendices | Bhanu | 06 Protocol and data, everyone's citations |

Everyone writes a few lines a week in `docs/report-notes/<name>.md`: what you built, what broke, what you decided and why. Chapter 5 and the viva come straight from these notes.
