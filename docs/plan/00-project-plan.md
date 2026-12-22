# MuleGraph requirements and project plan

> Copied from the planning document on 22 December 2026. For current tasks and status, use the GitHub issues. Known corrections are in [README.md](README.md).

Dec 15, 2026 · Md Muzaffar

## Overview

MuleGraph finds money-mule account networks in UPI-style payments by reading how money flows between accounts, then traces a reported scam forward to a list of accounts to freeze. The first build covers exactly eight features and nothing else. It is built in Python and React by a team of 3 for the Industrial Oriented Mini Project (22CS383), and is due around 26 Feb 2027 as a working demo with measured results, a 40–60 page report, slides and source code on GitHub.

| # | Feature | One-line goal |
| --- | --- | --- |
| 1 | Payment simulator | Agent-based UPI-style world with scam gangs, mules and a difficulty dial; perfect ground truth |
| 2 | Graph detection model | GraphSAGE + XGBoost scores every account at hourly checkpoints |
| 3 | Baselines | Rule checks and a per-account XGBoost, on the same features |
| 4 | Explanations | Plain-English "why flagged" reasons from SHAP |
| 5 | Alert workbench | Top-50 daily queue, account view with payment graph, case actions, audit trail |
| 6 | Follow the money | Trace a complaint forward in time to a freeze list with recoverable amounts |
| 7 | Replay mode | Play a test day back as if live, over WebSockets |
| 8 | Experiments and results page | MuleGraph vs baselines, difficulty dial, blind spot, golden hour, AMLworld |

| Person | Owns | Wants to learn |
| --- | --- | --- |
| Md Muzaffar | Model, explanations, tracing algorithm, experiments | Deep tech (GNNs, algorithms) |
| Battula Saharsha | Simulator, FastAPI + PostgreSQL, replay end to end, Docker | Full stack |
| Bhanu Teja Gupta Vuppu | React dashboard, both baselines, "why flagged" text, demo script | Full stack and some ML |

## Functional requirements

Every requirement below comes from the design decisions of 14 Dec 2026 and the submitted abstract. P0 must be in the demo; P1 is planned but can be cut if the schedule slips; P2 is a stretch goal.

### 1. Payment simulator

- P0: About 20,000 accounts across 6–8 fictional banks ("Bank A" to "Bank H"), 30–60 simulated days and about 1–2 million payments. Every account has a balance that never goes negative.
- P0: Four personas with daily lives: students, salaried people, shopkeepers and elderly people, linked by family transfers.
- P0: Innocent look-alikes, at least as many as the mules: shopkeepers forwarding collections to suppliers, festival collections, group bill-splitting, salary-day bursts.
- P0: Scam gangs run digital-arrest, investment and job scams. They recruit mules all through the period and move money victim → L1 mules → L2 mules → cash-out, across banks. Mules keep their normal lives.
- P0: About 1.5–2% of accounts become mules or cash-out accounts, in 60–80 rings, with at least 15–20 rings in the test period.
- P0: Difficulty dial, levels 1 to 5: camouflage, forwarding delay, hops before cash-out, split sizes, mule account age. One dataset per level, fixed seed.
- P0: Ground truth kept apart from what models see: role and ring per account, scam case per payment, a rupee-level taint ledger, and complaints with a reporting delay.
- P0: A 200-account toy dataset in week 1, so everyone can start at once.
- P1: Calibrated loosely to published NPCI UPI statistics (ticket size, person-to-person vs merchant split, hour-of-day curve), with sources cited.

### 2. Graph detection model

- P0: An account graph over a 7-day look-back, rebuilt at every hourly checkpoint.
- P0: GraphSAGE (PyTorch Geometric) embeddings plus per-account features go into XGBoost, which gives the final score.
- P0: Positive = mule L1, mule L2 or cash-out account, from its first scam-money receipt. Checkpoints before recruitment are left out.
- P0: Split by time and by ring: test rings are never seen in training. Fixed seeds; every run logged in MLflow.
- P0: Scores precomputed for every hourly checkpoint of the test window.

### 3. Baselines

- P0: Rule checks: high pass-through within a short dwell, a burst of new senders, a dormant account suddenly moving money.
- P0: Per-account XGBoost on the same features, without the graph.

### 4. Explanations

- P0: SHAP top factors for every flagged account, turned into plain-English sentences, e.g. "Received ₹48,000 from 9 new senders in 3 hours, then sent 96% out within 20 minutes."
- P2: GNNExplainer highlights the neighbouring payments that mattered most.

### 5. Alert workbench

- P0: Login with investigator and admin roles.
- P0: Alert queue: the top 50 new accounts each day, filling up through the day, with status NEW, FROZEN or FALSE.
- P0: Account view: profile, recent payments, 2-hop payment graph, and the "why flagged" list.
- P0: Freeze, False alarm and notes; every action lands in an audit trail with who and when.
- P0: Admin switches between loaded difficulty levels and resets cases for a fresh demo. The UI never runs training.
- P2: Learning loop: investigator decisions retrain the model, and the Results page shows the change.

### 6. Follow the money

- P0: Trace a complaint forward in time, up to 4 hops and 7 days, using only payments made before the complaint was reported.
- P0: FIFO taint rule; Sankey of the money-flow tree; freeze list with recoverable amount per account; amount already lost to cash-out.
- P0: Freeze all accounts on the list from the trace view.
- P1: Proportional taint rule, compared with FIFO against the simulator's ground truth.
- P1: Model scores decide which branches to chase first.
- P1: Export a freeze request as PDF or CSV.

### 7. Replay mode

- P0: Pick a test day and a speed; payments stream over a WebSocket and the queue fills as accounts enter the day's running top 50.
- P0: Ground truth stays hidden until a "reveal" at the end.
- P2: Real streaming with Kafka.

### 8. Experiments and results page

- P0: E1, MuleGraph vs rules vs per-account XGBoost, on difficulty level 3.
- P0: E2, all three methods on levels 1–5, each retrained per level.
- P0: E3, tracing accuracy of the FIFO rule against the taint ledger.
- P1: E3b golden hour (recoverable amount vs reporting delay), E4 blind spot (central vs per-bank view), E5 AMLworld HI-Small, and train-on-3, test-on-5.
- P0: The Results page shows every result, including where MuleGraph loses.

## Architecture and tech stack

MuleGraph has two halves. An offline Python pipeline simulates payments, trains the models, scores every hourly checkpoint and runs the experiments. An online app (FastAPI + PostgreSQL + React) reads those stored results, so the demo is fast, works without internet and cannot fail on a long training run. Ground truth lives in separate tables that only evaluation code and the Results page may read.

| Part | Choice | Why |
| --- | --- | --- |
| Language (offline) | Python 3.11 or 3.12 in a venv | PyTorch Geometric wheels may lag the newest Python (3.14 is installed locally) |
| Simulator | Own agent loop on NumPy + pandas; no agent framework | Fast enough for about 2M payments on a laptop; nothing to learn first |
| Data files | Parquet, one file per table per dataset | Small, fast, typed; the same files feed the model and the app loader |
| Graph model | GraphSAGE in PyTorch Geometric | Named in the abstract; inductive, so it scores accounts it has never seen |
| Classifier | XGBoost | Named in the abstract; strong on tabular features, works with SHAP |
| Explanations | SHAP TreeExplainer; GNNExplainer (P2) | Exact and fast for tree models |
| Experiment tracking | MLflow, local file store | Every number in the report traces back to a logged run |
| App database | PostgreSQL 16 | Cases, audit log, users, plus loaded payments, scores and explanations |
| API | FastAPI + SQLAlchemy 2 + Pydantic | Typed REST and WebSockets in one framework |
| Login | JWT, two roles, bcrypt password hashes | Enough for a demo; no outside service |
| Frontend | React + Vite + TypeScript, Mantine components | Fast builds; types shared with the API's contract |
| Payment graph view | Sigma.js + graphology | WebGL graph drawing; smooth with thousands of nodes |
| Charts and Sankey | Recharts | One library for the Results charts and the trace Sankey |
| Replay | FastAPI WebSocket reading stored payments | Looks live with no message broker |
| Running the demo | Docker Compose: db, api, web | One command; the ML pipeline stays outside Docker so the GPU is easy to use |
| Code hosting | One private GitHub repo, CI on every push | Each person's commits show who built what |

*Diagram: The offline pipeline writes results; the online app only reads them (MuleGraph architecture · offline pipeline and online app)*

Offline pipeline · Python scripts, run before the demo\
Online app · Docker Compose, what the demo runs\
scores and reasons\
Simulator · agents, gangs, mules · 5 difficulty levels\
Parquet files · payments, accounts · truth kept apart\
Features + graph · 7-day account graph · per-account features\
Train models · GraphSAGE + XGBoost · rules, per-account\
AMLworld HI-Small · public IBM dataset · experiments only\
Experiments · E1 to E5, MLflow · reads ground truth\
Score + explain · hourly checkpoints · SHAP top factors\
Loader · Parquet to tables · one set per level\
PostgreSQL · payments, scores · cases, audit, users\
FastAPI · REST and login · replay WebSocket\
React dashboard · queue, trace, replay · Results page\
Trace engine · FIFO, proportional · as of report time\
Investigator · reviews, freezes · in a browser

Scores, reasons and payments cross into PostgreSQL once, through the loader. After that, every screen and the trace engine read stored data, and only the Experiments step reads ground truth.

## Risks and constraints

The biggest risk is results that look too good to be true: a model scoring 0.99 on easy synthetic data, which professors will distrust. The second is time: about 10.5 weeks (15 Dec 2026 to about 26 Feb 2027) for 3 people. The plan keeps an end-to-end skeleton working from week 4, so every later feature is an add-on, not a dependency.

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Synthetic data too easy | Results look fake; credibility lost at the viva | Camouflage, innocent look-alikes, difficulty dial, ring-held-out split; report where MuleGraph loses |
| Ground-truth labels leak into features | Inflated numbers | Truth in separate `*_truth` tables; an automated test fails if feature or investigator code reads them |
| Simulator takes too long | Model and dashboard blocked | 200-account toy dataset in week 1; sim v1 by 4 Jan; sim v2 frozen 25 Jan |
| Late integration | Broken demo in February | Data contracts agreed in week 1; end-to-end skeleton by 11 Jan; weekly integration day |
| PyTorch Geometric install fails on Windows or Python 3.14 | Lost days in week 1 | Python 3.11/3.12 venv; pinned versions; Colab as a fallback |
| Saharsha has no GPU | Cannot train locally | Graphs of about 20k nodes train in minutes on CPU; heavy runs on Muzaffar's or Bhanu's GPU |
| AMLworld HI-Small (about 5M rows) is slow to process | Lost time in February | It is P1, not P0; use HI-Small only; precompute features once |
| Demo-day failure | Bad impression | Everything precomputed and offline; Docker Compose; backup video recorded in week 10 |
| Exams and Sankranti (around 14 Jan) | Slipped weeks | Feature freeze 1 Feb leaves 3+ weeks of buffer; report written alongside the build |
| "Did you copy this?" | Credibility | Own simulator, commit history from day 1, plain-language slides, reuse disclosed (PyG, XGBoost, SHAP, AMLworld) |
| MuleHunter.AI cannot be accessed | No direct comparison | State it as a limitation: a closed system, cited from RBI's public statements |

## Deliverables and evaluation

Six things are handed in at the final review, and every claim in the demo is backed by a measured number from a logged run. The headline number is the share of mules caught within 24 hours of their first scam money, with 50 alerts a day.

| Deliverable | What it contains |
| --- | --- |
| Working demo | The 8-step script below, live on one laptop, fully offline |
| Measured results | The metrics table below, as charts on the Results page and in the report |
| Report | 40–60 pages: introduction, literature survey, system analysis, design with UML, implementation, testing, results, conclusion |
| Slides | Final-review deck built from the report's diagrams and results; interim-review decks along the way |
| Source code | Private GitHub repo with README, CI, Docker Compose and a tagged release |
| Datasets and models | Seeded simulator outputs for levels 1–5 and the trained model files, so every result can be re-run |

| Metric | How it is measured | Compared against |
| --- | --- | --- |
| Caught within 24 hours (main number) | Share of mules that enter the daily top-50 queue within 24 hours of their first scam money, test period, level 3 | Rules; per-account XGBoost |
| PR-AUC | Area under the precision-recall curve over all test checkpoints | Rules; per-account XGBoost |
| Caught by end of test period | Share of test-period mules that ever enter the queue | Rules; per-account XGBoost |
| Detection delay | Median hours from first scam money to first appearance in the queue | Rules; per-account XGBoost |
| Robustness | PR-AUC and caught-within-24h at difficulty levels 1–5 | All three methods |
| Tracing accuracy | Share of the stolen amount located correctly, vs the taint ledger | FIFO vs proportional rule |
| Golden hour | Recoverable amount when the complaint is reported after 1, 6, 24 and 72 hours | Same complaints, different delays |
| Blind-spot loss | Caught-within-24h when each bank sees only its own customers, and rings no single bank fully sees | Central view |
| Public-data check | PR-AUC on AMLworld HI-Small | Rules; per-account XGBoost |
| Speed | Training time; scoring time per checkpoint; trace time per complaint | None: reported as is |

## Schedule

The three people work in parallel lanes so no one blocks another: Saharsha owns the simulator and backend, Muzaffar owns the model and algorithms, Bhanu owns the dashboard and baselines. The final demo is assumed to be 26 Feb 2027 until the exact date is confirmed.

*Chart: Features freeze on 1 Feb, leaving 3 weeks to test, write and rehearse (MuleGraph schedule · 3 people, 22 work items, 4 milestones)*

P1 items (proportional tracing, blind spot, AMLworld, export) start only after their P0 neighbours work, and anything unfinished on 1 Feb is cut, not squeezed into the last weeks. Report writing starts on 12 Jan from notes kept since week 1. The GitHub repo with CI and Docker Compose exists from day one, so packaging the demo is not a new task at the end.

## Demo script and scope

The demo walks one story through all eight features in about 10 minutes, on one laptop running Docker Compose with no internet.

1. Open the simulator's summary for difficulty level 3: 20,000 accounts, 8 banks, the planted rings, and why real UPI data cannot be used (simulator).
2. Log in as an investigator. Start replay of a test day at 1 simulated hour per 5 seconds: payments tick past and the alert queue fills as accounts enter the day's top 50 (replay).
3. Open the top alert. Show its 2-hop payment graph and the plain-English reasons, e.g. "9 new senders in 3 hours, 96% sent out within 20 minutes" (model and explanations).
4. Freeze it, mark another as a false alarm, add a note; open the audit trail (case actions).
5. A complaint arrives: "₹3,40,000 lost to a digital-arrest scam." Trace it: the Sankey shows victim → L1 → L2 → cash-out, and the freeze list shows what is still recoverable. Freeze all and export the request (follow the money).
6. Press "reveal": which alerts were real mules, and which the rules and per-account model missed (baselines).
7. Open the Results page: MuleGraph vs baselines, the difficulty-dial chart, the blind-spot bar and the golden-hour chart (experiments).
8. As admin, switch to difficulty level 5 and show the queue getting harder; say plainly where MuleGraph struggles (honest limits).

**Out of scope for this build:** real UPI, NPCI or bank data or integration; real-time streaming infrastructure (Kafka); federated or privacy-preserving cross-bank learning (future scope); mobile apps; production security; and any feature not in the list of eight.

**Open questions**

- Exact final review date around the end of February 2027, and the dates of the interim reviews.
- The guide's name and designation, still blank on the abstract.
- The college's report template: chapter order, fonts and whether UML diagrams are required in a set form.
- Which laptop runs the demo (16 GB RAM recommended for Docker plus the browser).
