# MuleGraph — Design

Date: 2026-12-14
Status: Draft, waiting for team approval
Course: Industrial Oriented Mini Project 22CS383 (III B.Tech CSE)
Team: Md Muzaffar, Battula Saharsha, Bhanu Teja Gupta Vuppu

Lines tagged **[call]** are choices I made and stated. The team has not explicitly agreed to them, so check those first.

---

## 1. Intent and why

Money from payment scams escapes through mule accounts: accounts that receive scam money and quickly pass it on in layers until it is cashed out. Existing checks look at one payment or one account at a time. The real warning sign is how money moves through a chain of accounts.

MuleGraph shows two things:

1. A graph model finds mule networks earlier and more reliably than rules or per-account models.
2. Once a scam is reported, the system can trace where the stolen money went and say which accounts to freeze, and how much is still recoverable.

The project is a final-year-style academic submission for a 3rd-year mini project. It is judged on three things:

- a live demo
- a presentation
- a 40–60 page report

The professors must find it impressive and believable as the team's own work. Section 11 covers the credibility rules.

### What the submitted abstract already promises (fixed, do not reopen)

- A Python simulator of UPI-style payments with planted mule patterns.
- IBM AMLworld (NeurIPS 2023) as a second, public dataset.
- A GraphSAGE GNN (PyTorch Geometric) combined with an XGBoost classifier.
- A web dashboard that shows each flagged account's payment chain and the reasons for the alert.
- A comparison against checking accounts one by one.
- RBI's MuleHunter.AI is cited as existing work. It is closed to outsiders, and that is stated as a limitation.

## 2. Goals, non-goals, anti-goals

**Goals**
- G1. Find mule accounts from the payment graph, and beat rule-based and per-account baselines on the same alert budget.
- G2. Trace a reported scam payment forward and produce a freeze list with a recoverable amount for each account.
- G3. Give investigators a workbench: alert queue, account view with reasons, case actions, trace view, and replay of a day.
- G4. Show two experiments that make the project more than a model:
  - **Difficulty dial:** how each method degrades as scammers hide better.
  - **Blind spot:** how many mule rings are missed when each bank only sees its own customers.
- G5. Produce honest, reproducible results, and the report and slides that go with them.

**Non-goals**
- Real UPI, NPCI or bank integration, or real customer data. All data is synthetic or public (AMLworld).
- Real-time streaming infrastructure (Kafka and the like). Replay mode fakes "live". Real streaming is a stretch goal only.
- Production security, multiple tenants, mobile app.
- Federated learning or privacy-preserving cross-bank sharing. The blind-spot experiment *motivates* it. It goes in "future scope".

**Anti-goals** (failure even if the code works)
- Results that look too perfect (for example 0.99 PR-AUC on easy synthetic data), which professors will rightly distrust. Results must show where the model struggles.
- A demo that depends on internet, a cloud GPU, or a long training run on the day.
- Anything that looks copied: a cloned GitHub project, an unexplained template UI, or jargon the team can't explain when asked.
- Ground-truth labels leaking into the model or into the investigator screens.

## 3. Constraints

- **Time:** start 2026-12-15, final demo around 2027-02-26, which is about 10.5 weeks.
  - Interim reviews are verbal or slides only.
  - The final review is demo + presentation + report.
  - Expect a Sankranti break around 14 Jan and possible internal exams.
- **People:**
  - Muzaffar: ML; has a GPU; wants deep tech.
  - Saharsha: backend; no GPU; wants full stack.
  - Bhanu: frontend; has a GPU; wants full stack and some ML.
- **Hardware:** everything must run on a laptop. Training must take minutes, not hours.
- **Report:** 40–60 pages in the usual JNTUH-style chapter format, with UML diagrams.

## 4. Approaches considered

### Demo shape
- **A. Live streaming detector.** Kafka-style real-time scoring. Impressive, but heavy infrastructure and fragile on demo day.
- **B. Investigation workbench.** Alert queue, account view, case actions. Solid and believable.
- **C. "Follow the money" tracing.** Start from a complaint and trace stolen funds to a freeze list. The most novel part for a mini project.
- **Chosen:** B + C + replay mode. A real day of simulated payments is played back over WebSockets, so it *looks* live without streaming infrastructure. A is a stretch goal.

### Data view
- **Per-bank view:** each bank sees only its own customers (realistic, but weaker).
- **Central view:** one viewer sees all banks' payments, like NPCI or a cyber-crime cell.
- **Chosen:** central view, plus the **blind-spot experiment**. Detection is re-run as if each bank saw only its own customers, and we measure what is lost.

### Simulator realism
- **Script-based:** hard-coded patterns. Fast, but the model learns the script.
- **Agent-based:** people with daily lives, gangs that recruit mules, money moving in layers.
- **Chosen:** agent-based, plus a **difficulty dial**.

### Dashboard actions
- **Read-only alerts** (rejected: no way to act on what the investigator sees).
- **Act on cases:** Freeze / False alarm, notes, audit trail.
- **Learning loop:** stored decisions retrain the model.
- **Chosen:** act on cases. The learning loop is a stretch goal.

## 5. System overview

```
 ┌──────────────┐  parquet   ┌───────────────┐  scores/explanations  ┌──────────────┐
 │  Simulator   │──────────▶ │ ML pipeline   │──────────────────────▶│  PostgreSQL  │
 │ (agents,     │            │ features,     │                       │ payments,    │
 │  gangs, dial)│──┐         │ GraphSAGE+XGB,│   trace results       │ scores, cases│
 └──────────────┘  │         │ baselines,    │──────────────────────▶│ users, audit │
                   │         │ tracing, exps │                       └──────┬───────┘
 ┌──────────────┐  │         └───────────────┘                              │
 │ AMLworld     │──┘ (offline experiments only)                     ┌──────▼───────┐
 │ HI-Small     │                                                   │  FastAPI     │
 └──────────────┘                                                   │ REST + WS    │
                                                                    └──────┬───────┘
                                                                    ┌──────▼───────┐
                                                                    │ React        │
                                                                    │ dashboard    │
                                                                    └──────────────┘
```

- **Offline path** (scripts, run once per dataset): simulate → build features → train → score at hourly checkpoints → explain → evaluate → load into Postgres.
- **Online path** (demo): FastAPI reads Postgres. Replay streams stored payments and score updates over a WebSocket. Tracing runs on request, against stored payments.
- **[call]** Scores are precomputed at hourly simulated checkpoints, not computed live. This keeps the demo fast and failure-proof, and it is honest: replay *is* a replay. Inference over about 20k nodes takes well under a second, so precomputing every hour of 60 days is cheap.
- **[call]** Docker Compose for Postgres + API + web. The ML pipeline runs as plain Python scripts outside Docker, so the GPU stays easy to use.

## 6. Simulator

### 6.1 World
- **[call]** About 20,000 accounts, 30–60 simulated days, about 1–2M payments. Fits a laptop or Colab.
- **[call]** 6–8 fictional banks (named "Bank A…H", not real bank names). Every account belongs to one bank. Bank sizes are uneven, like real market share.
- Every account has a balance. Balances never go negative, which tracing and ground truth depend on.
- **[call] How many mules:**
  - About 1.5–2% of accounts end up as mules or cash-out accounts (roughly 300–400), spread across 60–80 rings.
  - Gangs recruit **all through the period**, not all on day 1. New mules keep appearing, so each day's alert budget is a real race.
  - At least 15–20 rings must fall in the test period, so ring-held-out results are stable.
  - The innocent look-alikes (6.2) should be at least as many as the mules, so the top of the alert list is contested.
- Calibrated loosely to published NPCI UPI statistics:
  - average ticket size
  - person-to-person vs person-to-merchant split
  - time-of-day curve
- **[call]** Record the sources and numbers in the report.

### 6.2 Normal people (personas)

| Persona | Money in | Money out |
|---|---|---|
| Student | pocket money from family | canteen, recharges, friends |
| Salaried | monthly salary | rent, groceries, EMIs, family |
| Shopkeeper | many small customer payments | supplier payments, own withdrawals |
| Elderly | pension | bills, family, medicine |

- Family links connect personas, for example a parent sending a student pocket money.
- **Innocent look-alikes** must exist so the problem is not trivial **[call]**:
  - shopkeepers who collect many small payments and forward them to a supplier
  - festival or event collections
  - group bill-splitting
  - salary-day bursts

### 6.3 Scam gangs and mules
- A gang runs scam campaigns: digital-arrest, investment and job scams. Victims are drawn mostly from the elderly and salaried, with some students.
- The gang recruits mules:
  - students lured by commission
  - sold or rented accounts
  - dormant accounts that suddenly wake up
- Money moves in layers: victim → L1 mules → L2 mules → cash-out, by ATM withdrawal or merchant purchase. Each layer splits and forwards.
- **Mules also live normal lives.** They keep their persona's everyday payments, mixed in.
- Rings span several banks on purpose. This is what the blind-spot experiment measures.

### 6.4 Difficulty dial (levels 1–5) **[call on exact values]**

| Knob | Level 1 (easy) | Level 5 (hard) |
|---|---|---|
| Camouflage (share of normal activity mules keep) | almost none | heavy, like their persona |
| Forwarding delay | minutes | hours to 2 days |
| Hops before cash-out | 1 | 3–4 |
| Split sizes | round, large amounts | uneven, kept under rule thresholds |
| Mule account age | brand-new accounts | old or dormant accounts |

- One dataset is generated per level, with a fixed random seed.
- The main results use level 3.

### 6.5 Ground truth (never shown to models or investigators)
- The role of each account: normal, victim, mule_L1, mule_L2, cashout, gang. Plus a ring id.
- For each scam payment, the exact path of every rupee: a rupee-level **taint ledger**. It records which account held how much of which scam's money, at what time, and where it was cashed out.
- This lets tracing be scored exactly, which real-world data never allows. That is a key strength to state in the report.

## 7. Data contracts (agreed in week 1)

All simulator output is Parquet. Postgres mirrors what the app needs.

- **accounts**: account_id, bank_id, persona, opened_at, initial_balance
- **accounts_truth** (a separate file or table; models and investigators never read it): account_id, role, ring_id, recruited_at
- **payments**: txn_id, ts, src_account, dst_account, amount, channel (P2P / P2M / ATM_CASHOUT), src_bank, dst_bank
- **payments_truth**: txn_id, scam_case_id (null if clean)
- **taint_ledger**: scam_case_id, account_id, ts, amount_in, amount_out, held_after
- **complaints**: complaint_id, victim_account, txn_id, amount, reported_at
  - Generated from victims with a reporting delay of a few hours to a few days **[call]**.
- **scores**: model_name, checkpoint_ts, account_id, score, rank
- **explanations**: model_name, checkpoint_ts, account_id, top_factors (JSON list of {feature, value, contribution}), text
- **cases**: case_id, account_id, status (NEW / FROZEN / FALSE), assigned_to, notes, created_at, updated_at
- **audit_log**: id, user_id, action, target, ts, detail
- **users**: id, name, role (investigator / admin), password_hash

**Leakage rule:** the feature builder and the API's investigator endpoints must never import or query the `*_truth` tables or `taint_ledger`. Only evaluation code and the Results page read them. Add a test that checks this.

## 8. Detection model

### 8.1 Graph
- Nodes are accounts. Edges are aggregated payments from src to dst inside a look-back window, with these edge features:
  - count
  - total amount
  - first and last time
  - median gap between payments
- **[call]** Look-back window: the last 7 simulated days, rebuilt at each scoring checkpoint.

### 8.2 Per-account features (also used by the baselines)
- Counts and amounts, in and out.
- Number of unique counterparties, and how many are new.
- **Pass-through ratio:** money out ÷ money in within 24 hours.
- **Dwell time:** median time between money arriving and money leaving.
- Fan-in and fan-out.
- Night-time share.
- Round-amount share.
- Account age, and days since last activity (dormancy).
- Share of counterparties at other banks.

### 8.3 Models
- **Baseline 1 — Rules:** hand-written checks of the kind banks describe publicly, for example:
  - a high pass-through ratio within a short dwell
  - a burst of new senders
  - a dormant account that wakes up and moves large amounts

  The output is a score that the Results page can compare.
- **Baseline 2 — Per-account XGBoost:** section 8.2 features only, no graph.
- **MuleGraph model:**
  1. GraphSAGE (PyTorch Geometric) produces node embeddings from the graph.
  2. Those embeddings plus the per-account features go into XGBoost.
  3. The final score is XGBoost's output.
- **Task:** node classification. Positive = mule_L1, mule_L2 or cashout. Victims and gang accounts are not positive **[call]**.

### 8.4 Training and splits
- Split by **time** and by **ring** **[call]**:
  - train on early days
  - test on later days
  - test rings are never seen in training

  This stops the model memorising specific rings.
- Fixed seeds. MLflow logs every run: parameters, metrics, and the model file.
- **[call]** Use Python 3.11 or 3.12 (in a venv or conda env), because PyTorch Geometric wheels may lag the newest Python.

### 8.4a Labels over time **[call]**
- An account is positive from its **first scam-money receipt** onward.
- Checkpoints before it was recruited are left out of training and evaluation, not counted as negative. This avoids teaching the model that a future mule is "normal", and also avoids leaking future labels.
- Mules recruited during the test period therefore never show up as positives in training.

### 8.5 Explanations
- SHAP on XGBoost gives the top contributing factors.
- Each factor is turned into plain English using templates, for example: *"Received ₹48,000 from 9 new senders in 3 hours, then sent 96% of it out within 20 minutes."*
- GNNExplainer is a **stretch** goal. If it is built, it highlights the most important neighbouring payments in the account's graph view.

## 9. Money tracing ("Follow the money")

**Input:** a complaint, meaning a victim payment and its amount.

**As-of time [call]:** a trace runs **as of the complaint's `reported_at` time**.
- It only follows payments made before then.
- "Recoverable" means what was held at that moment.
- This matches what a real investigator could see. Using all the data would show money the investigator couldn't know about, and would make the freeze list look better than it really is.
- In replay, a complaint can only be traced once the replay clock has passed its `reported_at`.

**Steps**
1. **Search.** Start at the receiving account. Follow only payments that happened *after* the money arrived (temporal forward search). Go up to K hops **[call: K=4]**, within a time window **[call: 7 days]**.
2. **Taint rules.** Decide how much of each outgoing payment counts as "stolen money":
   - **FIFO:** money leaves in the order it arrived.
   - **Proportional:** each outgoing payment carries the account's current share of tainted money.

   Both rules are implemented and compared against the simulator's taint ledger.
3. **Prioritise.** When the tree branches widely, chase high-risk branches first, using the model's scores. This links detection to tracing.
4. **Output:**
   - a money-flow tree, shown as a Sankey diagram
   - a **freeze list**: each account still holding tainted money, with recoverable amount = min(tainted amount held, current balance)
   - the amount already lost to cash-out

**Metrics**
- Percentage of the stolen amount correctly located, compared with the taint ledger.
- Recoverable amount found.
- Tracing time.

## 10. Evaluation and experiments

**Main metrics**
- PR-AUC.
- **Recall at budget:** share of mules caught when investigators can review only the top 50 alerts per day.
- **Detection delay:** hours from a mule's first scam payment to its first appearance in the top-50 alerts.
- Tracing accuracy, as defined in section 9.

**Experiments**

| # | Experiment | Data | Priority |
|---|---|---|---|
| E1 | MuleGraph vs rules vs per-account XGB | sim level 3 | Must |
| E2 | Difficulty dial: all three methods across levels 1–5 | sim 1–5 | Must |
| E3 | Tracing: FIFO vs proportional vs ground truth | sim level 3 | Must (FIFO), Should (proportional) |
| E3b | "Golden hour": recoverable amount vs how quickly the complaint was reported (1h, 6h, 24h, 72h) | sim level 3 | Should |
| E4 | Blind spot: central vs per-bank views | sim level 3 | Should |
| E5 | Same models on AMLworld HI-Small | AMLworld | Should |
| E6 | Learning loop: retrain with investigator labels | sim | Stretch |

**Alert queue rule [call]** (used by the metrics, the API and replay alike)
- At every hourly checkpoint, the day's queue holds the **top 50 accounts by their highest score so far that day**.
- Accounts already alerted on an earlier day, or already marked FROZEN or FALSE, are skipped, so their slots go to new accounts.
- At midnight the day's queue is final and a new one starts.
- In replay, "crossing the threshold" means entering this running top 50.
- **Detection delay** = hours from a mule's first scam-money receipt to the first checkpoint where it is in the queue.
- **Recall at budget:** report it two ways:
  - *caught within 24 hours of first scam money*. This is the main number, and it separates methods even when the total number of reviews is large.
  - *caught by the end of the test period*.
- **Gangs from before the measured days** are taken out of the queue when we measure, as if they had already been dealt with. The measured queue starts empty, so they would otherwise fill it first, and a small queue would only show how long that takes. PR-AUC leaves them out too. Accounts of gangs that start later stay in.

**E2 training [call]**
- Each method is retrained on each level (a fair "can it learn harder patterns" test).
- One extra Should row: train on level 3, test on level 5 ("what happens when scammers adapt").

**Which days are shown [call]**
- The dashboard, replay and results only use **test-period days**. Training days would look unfairly good.
- The test window is the last ~15 simulated days. That gives plenty of days to demo.

**Blind-spot method [call]**
- For each bank, build the graph it would see:
  - its own accounts
  - every payment touching its own accounts
  - counterparties at other banks as bare nodes, with no features beyond the payments it saw
- Train and score per bank, and give each bank a share of the 50-alert budget in proportion to its size.
- Compare the combined per-bank recall with central recall. Also report how many rings were never fully visible to any single bank.

**AMLworld notes [call]**
- AMLworld labels transactions, not accounts. An account counts as positive if it took part in any laundering transaction.
- Use HI-Small only, for size.
- AMLworld also has bank columns, so E4 on AMLworld is a possible extra, but not planned.

**Honesty rule:** report every result, including where MuleGraph does not win (for example at level 1, where rules may already be good enough).

## 11. Credibility rules (from the team's concerns)

- Use plain language in slides and report. Every term on a slide must be explainable by whoever presents it.
- State a single research question up front:
  > "Does looking at how money flows between accounts find mule networks that per-account checks miss, and how much is lost when each bank sees only its own customers?"
- Disclose reuse openly:
  - PyG GraphSAGE layers
  - XGBoost and SHAP libraries
  - the AMLworld dataset
  - NPCI statistics
- **[call]** Use one private GitHub repo, where each member commits their own work from day one. The commit history is proof of authorship if anyone questions it.
- Present MuleHunter.AI as closed: "we could not access it; it is not open for comparison" is a stated limitation, not a weakness to hide.

## 12. Dashboard and API

### 12.1 Screens

**Login.** Two roles.
- An investigator acts on cases.
- An admin can also **switch between datasets already loaded** (difficulty levels 1–5) and reset case data for a fresh demo.
- **[call]** The UI never starts the simulator or the training. Those stay offline scripts, so there is no job runner.
- **[call]** AMLworld appears only on the Results page, not in the workbench, because it has no personas, complaints or taint ledger.
- **[call]** Results are visible to both roles.

**Alert queue**
```
┌ MuleGraph ── Day 34 ▾ ── Model: MuleGraph ▾ ───────────── Priya (Investigator) ┐
│ #  Account      Bank  Risk  Status   Top reason                                  │
│ 1  AC-10482     C     0.97  NEW      9 new senders in 3h, 96% sent out in 20 min │
│ 2  AC-07731     A     0.94  NEW      Dormant 140 days, then ₹2.1L moved in 1 day │
│ 3  AC-15520     F     0.91  FROZEN   Linked to 3 already-frozen accounts         │
│ …                                       (top 50 per day)                         │
└──────────────────────────────────────────────────────────────────────────────────┘
```

**Account view**
```
┌ AC-10482 · Bank C · Student · Risk 0.97 ───────────────────────────────────────┐
│ [ 2-hop payment graph (Sigma.js) ]          Why flagged                         │
│   victims ──▶ (AC-10482) ──▶ L2 mules       • 9 new senders in 3 hours          │
│   node colour = risk, size = amount         • 96% forwarded within 20 minutes   │
│                                             • 4 of 6 receivers are high-risk    │
│ Recent payments (table)                     [Freeze] [False alarm] [Add note]   │
│                                             History: Priya viewed 10:42 …       │
└────────────────────────────────────────────────────────────────────────────────┘
```

**Trace a complaint**
```
┌ Complaint CMP-221 · ₹3,40,000 · reported 6h after payment ─────────────────────┐
│ [ Sankey: victim ▶ L1 (3 accts) ▶ L2 (7 accts) ▶ ATM cash-out / still held ]    │
│ Freeze list                         Held now   Recoverable                      │
│ AC-15520  Bank F                    ₹82,000    ₹82,000                          │
│ AC-09114  Bank B                    ₹41,500    ₹41,500                          │
│ Lost to cash-out: ₹1,12,000         Rule: FIFO ▾                                │
│ [Freeze all]  [Export freeze request (PDF/CSV)]                                 │
└────────────────────────────────────────────────────────────────────────────────┘
```

**Replay**
- Pick a day and a speed (for example 1 simulated hour per 5 seconds).
- Payments flow as a live ticker, and a small network animation highlights scam flows as they happen.
- The alert queue fills up as risk scores cross the threshold.
- **[call]** Ground truth is never shown during replay. A "reveal" toggle at the end shows which alerts were real mules.

**Results.** Charts for:
- E1: comparison table + PR curves
- E2: line chart of PR-AUC and recall against difficulty level, one line per method
- E3: tracing accuracy bars
- E4: blind-spot bar, central vs per-bank
- E5: the AMLworld table

### 12.2 API (FastAPI) **[call on exact paths]**
- `POST /auth/login`
- `GET /alerts?day=&model=`
- `GET /accounts/{id}` (profile, recent payments, explanation)
- `GET /accounts/{id}/graph?hops=2`
- `POST /cases/{account_id}/action` (freeze / false_alarm / note); every action writes to `audit_log`
- `POST /trace` (complaint id, taint rule) → tree + freeze list
- `GET /trace/{id}/export`
- `GET /results`
- `WS /ws/replay?day=&speed=`

### 12.3 Frontend stack **[call]**
- React + Vite + TypeScript.
- Sigma.js with graphology for graph views.
- Recharts for charts and the Sankey.
- A plain component library, such as Mantine or shadcn/ui.

## 13. Team split

Each person owns their part from end to end, and writes its report chapter as they build it.

**Muzaffar — ML and algorithms (deep tech)**
- Feature builder, GraphSAGE + XGBoost model, SHAP explanations, and the hourly scoring pipeline.
- The money-tracing algorithm: temporal search, FIFO and proportional rules, and score-guided search.
- Experiments E1–E5 and MLflow tracking. Stretch: GNNExplainer and the learning loop.
- Co-designs the gang and mule behaviour and the difficulty dial with Saharsha, because the model has to fight it.

**Saharsha — simulator and backend (full stack)**
- The simulator engine: personas, banks, balances, gangs, layering, the difficulty dial, NPCI calibration, the taint ledger, and complaints.
- FastAPI and PostgreSQL: schema, loaders, all REST endpoints, login with roles, case actions and audit log, and the trace endpoint (wrapping Muzaffar's algorithm).
- **Replay end to end** **[call]**: the WebSocket server *and* the React replay page. This gives him frontend experience too.
- Docker Compose.

**Bhanu — dashboard and baselines (full stack + some ML)**
- The React app: login, alert queue, account view with Sigma.js, trace view with Sankey, freeze-request export, and the Results page.
- The two baselines (rules and per-account XGBoost). This is his ML piece, and it uses the same features as the main model.
- The plain-English "why flagged" templates, which turn SHAP factors into sentences.
- **[call]** Owns UI consistency and the demo script.

**Shared**
- Week 1: data contracts.
- Weekly integration on a fixed day.
- Slides for each interim review.
- Report assembly.

## 14. Timeline (2026-12-15 → about 2027-02-26)

| Week | Dates | Simulator / backend (S) | ML (M) | Frontend (B) |
|---|---|---|---|---|
| 1 | Dec 15–21 | Repo and contracts; **toy dataset** (200 accounts, 1 gang) | Feature builder on toy data | App shell, login page, mock-data alert queue |
| 2 | Dec 22–28 | Personas, banks, balances | GraphSAGE + XGB first version on toy data | Account view with mock graph |
| 3 | Dec 29–Jan 4 | Gangs, mules, layering, taint ledger; **sim v1** | Retrain on sim v1; MLflow | Baselines (rules, per-account XGB) |
| 4 | Jan 5–11 | Postgres schema, loaders, alerts and accounts API | Hourly scoring + SHAP into DB | Wire real API; **end-to-end skeleton working** |
| 5 | Jan 12–18 (Sankranti) | Case actions, audit log, roles | FIFO tracing + trace API logic | "Why flagged" templates; case action UI |
| 6 | Jan 19–25 | Difficulty dial + look-alikes; **sim v2 frozen** | Time/ring split; E1 first results | Trace view + Sankey + freeze list |
| 7 | Jan 26–Feb 1 | Replay WebSocket + replay page | E2 difficulty dial; proportional tracing | Results page; export; polish. **Feature freeze 1 Feb** |
| 8 | Feb 2–8 | Docker Compose; bug fixes | E3, E4 blind spot, E5 AMLworld | Results page filled with real numbers |
| 9 | Feb 9–15 | Report chapters; tests | Report chapters (model, results) | Report chapters (UI, testing); demo script |
| 10 | Feb 16–22 | Dry run 1, fixes | Dry run 1, fixes | Backup demo video |
| 11 | Feb 23–26 | Final dry run; buffer | | |

### Cut-line (what gets dropped first if time runs out)
- **Must:**
  - simulator with agents and difficulty dial
  - GraphSAGE+XGB vs both baselines (E1, E2)
  - alert queue, account view, case actions, login
  - FIFO tracing with Sankey and freeze list
  - replay
- **Should:**
  - proportional tracing
  - blind-spot experiment (E4)
  - AMLworld results (E5)
  - freeze-request export
- **Stretch:**
  - learning loop (E6)
  - GNNExplainer
  - real streaming
  - blind spot on AMLworld

**Interim reviews:** at each review, show the slides plus whatever runs. From week 4 onward the end-to-end skeleton is always demo-able, in case a demo is asked for.

## 15. Report outline (40–60 pages) **[call: owners]**

| Chapter | Contents | Owner | ≈ pages |
|---|---|---|---|
| 1 | Introduction: problem, motivation, research question, objectives | Muzaffar | 4 |
| 2 | Literature survey: mule detection, GNNs for AML, AMLworld, MuleHunter.AI, tracing | All (split) | 8 |
| 3 | System analysis: existing vs proposed, feasibility, requirements | Saharsha | 5 |
| 4 | System design: architecture, DFD, UML (use case, class, sequence, activity), ER | Saharsha + Bhanu | 9 |
| 5 | Implementation: simulator, model, tracing, backend, frontend | All (own parts) | 12 |
| 6 | Testing: unit, integration, leakage test, UI tests | Bhanu | 4 |
| 7 | Results: E1–E5, screenshots, discussion of failures | Muzaffar | 8 |
| 8 | Conclusion and future scope: federated learning, real streaming, bank pilots | Muzaffar | 2 |
| — | References, appendices (data contracts, API list) | Bhanu | 3 |

## 16. Risks

| Risk | Effect | Mitigation |
|---|---|---|
| Synthetic data too easy | Results look fake | Camouflage, innocent look-alikes, difficulty dial, ring-held-out split, report failures |
| Simulator takes too long | Everyone blocked | Toy dataset in week 1; sim v1 by week 3; freeze v2 by week 6 |
| Late integration | Broken demo | Contracts in week 1; end-to-end skeleton by week 4; weekly integration day |
| Label leakage | Inflated results | Separate `*_truth` tables; automated test that features never read them |
| AMLworld size or setup | Lost time | HI-Small only; it is a "Should", not a "Must" |
| Demo-day failure | Bad impression | Everything precomputed and offline; Docker Compose; backup video |
| Exams and holidays | Slips | Feature freeze 1 Feb leaves 3+ weeks of buffer |
| "Did you copy this?" | Credibility | Own simulator, commit history, plain-language slides, disclosed reuse |

## 17. Left to the builder

- Exact feature formulas, hyperparameters, thresholds for the rules baseline, and the GraphSAGE depth and width.
- Internal code structure, module layout, test framework, and linting.
- Visual styling and colours, as long as the screens contain what section 12 lists.
- Exact simulator probabilities, as long as the NPCI calibration targets and the difficulty-dial behaviour hold.
- How the alert budget is split per day when the replay starts mid-day.
