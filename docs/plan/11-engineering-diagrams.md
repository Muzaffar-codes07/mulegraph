# 11 Engineering diagrams

> Copied from the planning document on 22 December 2026. For current tasks and status, use the GitHub issues. Known corrections are in [README.md](README.md).

Every diagram the build and the report need, in one place. Build from them in weeks 1–4; copy them into chapter 4 (System design) at the end. Names in the diagrams match the code paths in 07 Repo setup and the data shapes in 06 Protocol and data, so a diagram and the code can be checked against each other. If the code changes, change the diagram in the same week.

| # | Diagram | Kind | Report section | Drawn by (for the report) |
| --- | --- | --- | --- | --- |
| D1 | System architecture | Layered block diagram | 4.1 | Saharsha |
| D2 | Context diagram | DFD level 0 | 4.2 | Saharsha |
| D3 | Main processes | DFD level 1 | 4.2 | Saharsha |
| D4 | Use cases | UML use case | 4.3 | Bhanu |
| D5 | Core classes | UML class | 4.4 | Bhanu |
| D6 | Database | ER diagram | 4.5 | Saharsha |
| D7 | Triage and freeze | UML sequence | 4.6 | Bhanu |
| D8 | Trace a complaint | UML sequence | 4.6 | Bhanu |
| D9 | Replay a day | UML sequence | 4.6 | Bhanu |
| D10 | Offline pipeline | UML activity | 4.7 | Bhanu |
| D11 | Detection model | Model architecture | 4.8 | Muzaffar |
| D12 | Money tracing | UML activity | 4.8 | Muzaffar |
| D13 | Deployment | UML deployment | 4.9 | Saharsha |
| D14 | Screen navigation | User flow | 4.10 | Bhanu |

The case-status state diagram (UML state) is in 05 Flows; use it as section 4.7b.

The drawings themselves did not survive the export. The labels below are what each one contains, in reading order.

## D1 System architecture

*Diagram: Offline scripts compute every score; the app only reads and replays them (D1 system architecture · offline pipeline and online app)*

Offline pipeline (Python scripts)\
Online app (Docker Compose)\
Simulator · mulegraph/sim: personas, gangs, dial, ledger\
Parquet dataset per level · data/sim/levelN_seed42, truth kept apart\
Snapshots and features · mulegraph/features: 7-day graph, 18 features\
Models · GraphSAGE + XGBoost, rules, per-account\
Hourly scoring and SHAP · mulegraph/score: scores and explanations\
Experiments E1 to E6

The left half runs once per dataset on a laptop; the right half is what reviewers see. The loader is the only bridge between them, so the demo never simulates or trains anything live.

## D2 Context diagram (DFD level 0)

*Diagram: MuleGraph exchanges data with two user roles and two public data sources (D2 context diagram · DFD level 0)*

0 · MuleGraph · system\
Investigator\
Admin\
IBM AMLworld dataset\
NPCI UPI statistics\
login, case actions,\
complaint to trace\
alerts, reasons,\
trace, freeze list\
freeze request PDF\
switch dataset level,\
reset case data\
results E1 to E5,\
audit log\
HI-Small payments\
for experiment E5\
ticket size, P2P/P2M,\
hour-of-day curve\
Rectangle = external entity, circle = process, arrow = data flow

The simulator, model and tracer all sit inside process 0. The two public sources only feed calibration and experiment E5.

## D3 Main processes (DFD level 1)

*Diagram: Payments and scores are the hubs every later process reads (D3 main processes · DFD level 1, Gane–Sarson notation)*

Process 0 from D2 splits into six. Ground truth (D2) flows only into 6.0, which is the leakage rule drawn as a picture: nothing an investigator sees is built from it.

## D4 Use case diagram

*Diagram: Investigators work cases; the admin also chooses which dataset is loaded (D4 use case diagram · 2 actors, 13 use cases)*

MuleGraph dashboard\
Investigator\
Admin\
Log in\
View alert queue\
Inspect account\
Freeze account\
Mark false alarm\
Add note\
Trace complaint\
Watch replay\
View results\
Switch dataset level\
Reset case data\
Record audit entry\
Export freeze request\
«include» from all three actions\
«extend»\
Admin can do everything an investigator can

Every case action includes an audit entry, so the history on the account view can never miss a step. Export only extends a trace: you cannot export a freeze request without tracing first.

## D5 Class diagram

*Diagram: One scorer interface lets the two baselines and MuleGraph be swapped and compared (D5 class diagram · simulator, scorers, tracing)*

SimConfig · level: int · seed: int = 42 · days: int = 45 · n_accounts: int = 20000 · from_yaml(path): SimConfig\
World · cfg: SimConfig · rng: numpy Generator · run(): SimOutput\
SimOutput · accounts: DataFrame · payments: DataFrame · complaints: DataFrame · truth tables: DataFrame · write(out_dir: Path)\
«interface» · BaseScorer · name: str · fit(train, val) · score(cp): Series\
RulesScorer · thresholds: dict · fit(train, val) · score(cp): Series\
HybridModel · sage: MuleSAGE · xgb: XGBClassifier · fit(train, val) · score(cp): Series · explain(cp): DataFrame\
PerAccountScorer · xgb: XGBClassifier · fit(train, val) · score(cp): Series\
«utility» · queue and trace · budget = 50 · max_hops = 4 · queue_at(...): Series · trace(...): TraceResult\
MuleSAGE · hidden = 64, out = 32 · conv_in, conv_out: SAGEConv · forward(data): (logits, emb)\
TraceEdge · src, dst: str · ts: datetime · amount, tainted: int · hop: int\
TraceResult · edges: list[TraceEdge] · freeze_list: list[FreezeRow] · lost_to_cashout: int · untraced: int\
FreezeRow · account_id, bank_id: str · tainted_held: int · recoverable: int\
cfg\
«create»\
«reads»\
1\
«create»\
*\
*

All three detectors implement `BaseScorer`, so scoring, the alert queue and every experiment treat them the same way; only `HybridModel` owns a graph network. `queue_at` and `trace` are plain functions, shared by the API, replay and the experiments.

## D6 ER diagram

*Diagram: Every investigator table hangs off accounts; truth tables sit apart (D6 ER diagram · PostgreSQL, crow’s foot notation)*

audit_log · PK id · FK user_id · action, target · ts, detail\
users · PK id · name · role · password_hash\
accounts_truth · PK, FK account_id · role · ring_id · recruited_at\
cases · PK case_id · FK account_id · FK assigned_to · status, notes · created_at, updated_at\
accounts · PK account_id · bank_id, persona · opened_at · initial_balance\
scores · PK model, ts, account_id · FK account_id · score, rank\
complaints · PK complaint_id · FK victim_account · FK txn_id · amount, reported_at\
payments · PK txn_id · FK src_account · FK dst_account · ts, amount, channel · src_bank, dst_bank\
explanations · PK model, ts, account_id · FK account_id · top_factors (JSON) · text\
payments_truth · PK, FK txn_id · scam_case_id\
taint_ledger · scam_case_id · FK account_id · ts, amount_in, amount_out · held_after\
0..1\
0..1\
src\
dst\
by case\
\|\| = one, crow's foot = many. Every table also has dataset_id; taint_ledger.account_id links to accounts (not drawn).

An account has many payments as sender and as receiver, many scores and explanations (one per model per hour), and at most one case. The three truth tables join only to `accounts` and `payments`, and only the results router reads them.

## D7 Sequence: triage and freeze

*Diagram: Every case action is written with its audit entry in one transaction (D7 sequence · alert queue, account view, freeze)*

Investigator\
React app\
FastAPI\
PostgreSQL\
1 open Alerts for a day\
2 GET /alerts?day=&model=\
3 SELECT scores, cases\
4 rows\
5 queue_at(), top 50\
6 50 alerts + top reason\
7 alert queue\
8 open an account\
9 GET account and graph\
10 payments, edges, reasons\
11 rows\
12 graph and reasons\
13 account view\
14 click Freeze\
15 POST /cases/:id/action\
16 UPDATE case, INSERT audit\
17 committed\
18 status FROZEN, history\
19 FROZEN badge

Steps 3–5 are the alert queue rule from 04 TRD running inside the API. Step 16 writes the case change and its audit entry together, so the history on screen can never disagree with the status.

## D8 Sequence: trace a complaint

*Diagram: A trace sees only payments made before the complaint was reported (D8 sequence · trace a complaint, freeze all, export)*

Investigator\
React app\
FastAPI\
trace()\
PostgreSQL\
1 pick a complaint\
2 POST /trace\
3 complaint, payments\
4 rows before report\
5 trace(rule=fifo)\
6 walk up to 4 hops\
7 TraceResult\
8 edges, freeze list\
9 Sankey, freeze list\
10 Freeze all\
11 POST action, each\
12 cases + audit_log\
13 all FROZEN\
14 Export PDF\
15 GET .../export\
16 PDF file\
17 download

The API loads only payments up to the complaint's `reported_at` (step 4), so a trace never uses money movements the bank could not yet have seen. Freeze all reuses the case action from D7, once per account on the freeze list.

## D9 Sequence: replay a day

*Diagram: Replay streams stored payments; truth appears only after the day ends (D9 sequence · replay over a WebSocket)*

loop: each simulated hour\
Investigator\
Replay page\
FastAPI WS\
queue_at()\
PostgreSQL\
1 pick day, speed\
2 open /ws/replay\
3 payments, scores\
4 rows, time order\
5 clock\
6 payment (many)\
7 queue_at(hour)\
8 top 50 so far\
9 queue update\
10 live view\
11 pause or speed\
12 control message\
13 end of day\
14 Reveal\
15 GET /results\
16 real mules marked\
17 hits and misses

Each simulated hour the server sends the clock, that hour's payments and the updated queue, all read from stored data. Ground truth is fetched only after the end message, when the investigator presses Reveal.

## D10 Activity: offline pipeline

*Diagram: Nothing is loaded into the app until the pipeline tests pass (D10 activity · make pipeline LEVEL=N, with owner swimlanes)*

Simulator: Saharsha · Model: Muzaffar · Baselines: Bhanu · Backend: Saharsha\
Read levelN.yaml\
Simulate hour by hour\
Write Parquet, truth\
Build snapshots · and 18 features\
Train GraphSAGE · on first 60% of days\
Train XGBoost on · embeddings + features\
Tune rule thresholds · on validation days\
Train per-account · XGBoost on features\
Score every hour, · SHAP top 5 reasons\
Tests pass?\
Fix data or code, · rerun the pipeline\
Run E1, write · results/e1.json\
make load LEVEL=N · into PostgreSQL\
no\
yes\
fork\
join

Each lane is one person's code. The fork is where Muzaffar's model and Bhanu's baselines train side by side on the same features; the join is where `make pipeline` waits for both before scoring. E2–E5 run afterwards with `make experiments`, once every level exists.

## D11 Detection model architecture

*Diagram: The graph network turns neighbourhoods into 32 numbers; XGBoost makes the call (D11 detection model · GraphSAGE + XGBoost hybrid)*

Snapshot graph, last 7 days · nodes = accounts, edges = payments\
18 account features · pass-through, dwell, new senders, ...\
GraphSAGE (PyTorch Geometric) · In-edges · 2 layers, 64 wide · Out-edges · 2 layers, 64 wide\
32-number embedding · in and out joined, then one linear layer\
Training head (GNN only) · logits, cross-entropy with pos_weight · trained on the first 60% of training days\
XGBoost, depth 6, 400 trees · input: 32 + 18 = 50 numbers · trained on the last 40% of training days\
Mule score, 0 to 1 · every account, every simulated hour\
Alert queue · queue_at(): top 50 new accounts a day\
SHAP TreeExplainer · 32 embedding parts summed as one factor\
Reason templates · top 5 factors become sentences\
Why flagged list · shown on the Account page\
node inputs\
32 numbers\
18 features

The dashed head exists only to train the GNN; at scoring time only the 32-number embedding is used. Training the two halves on different days stops XGBoost from trusting embeddings the GNN has memorised.

## D12 Activity: money tracing

*Diagram: Tracing follows stolen money until it is held, cashed out or out of reach (D12 activity · trace(), FIFO or proportional)*

Load the complaint · victim payment, amount, reported_at\
Start the frontier · receiving account, tainted amount, hop 1\
Frontier empty?\
Freeze list = taint still held · plus lost to cash-out · and untraced amounts\
Take the next account\
List its out-payments · after arrival, up to reported_at, 7 days\
Split the taint · FIFO or proportional rule\
Receiver is CASH_*?\
Add to lost to cash-out\
Hop below 4?\
Add to untraced\
Add receiver to frontier · highest score first if over 10 payments\
yes\
no\
yes\
no\
no\
yes\
repeat

Every rupee ends in one of three places: still held (the freeze list), cashed out, or untraced past hop 4 or the 7-day window. Experiment E3 checks those three amounts against the simulator's taint ledger.

## D13 Deployment diagram

*Diagram: The demo runs from one laptop with the network off (D13 deployment · demo laptop, GPU laptop, GitHub)*

«device» Demo laptop, Windows 11\
Browser at localhost:8080\
Docker Compose (WSL 2)\
web · React build · :8080\
api · FastAPI, Uvicorn · :8000 REST, WS\
db · PostgreSQL 16 · :5432\
data/, results/ · mounted into api\
pgdata · named volume\
«device» GPU laptop · Python 3.11 + PyG · make pipeline · make experiments · MLflow on :5000 · writes data/, results/\
GitHub (private) · main + pull requests · Actions CI every push

Everything the reviewers see runs in three containers on one laptop, with data mounted from disk, so the demo needs no network. The GPU laptop and GitHub matter only before demo day; the demo laptop clones the same repo.

## D14 User flow: screen navigation

*Diagram: Every screen is at most two clicks from the alert queue (D14 user flow · screens and the clicks between them)*

App shell with top navigation\
Login · two roles\
Alerts · home\
Complaints · by day\
Replay · one day\
Results · E1 to E5\
Settings · admin only\
Account · graph and reasons\
Trace · Sankey, freeze list\
Case action · Freeze, False, Note\
Freeze request · PDF or CSV download\
click a row\
pick one\
act\
Freeze all\
export\
The top row is the navigation bar: each of those pages is one click from any other.

Alerts is the home page after login. Case actions open as a dialog on the Account page, and Freeze all on the Trace page runs the same action for every account on the freeze list. The step-by-step flows behind these screens are in 05 Flows.
