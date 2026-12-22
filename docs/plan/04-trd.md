# 04 TRD

> Copied from the planning document on 22 December 2026. For current tasks and status, use the GitHub issues. Known corrections are in [README.md](README.md).

This tab fixes how each part works inside, with the numbers to start from. Values marked "tunable" are first guesses; the owner may change them during calibration, but must log the change in MLflow or the report notes.

## Simulator

**Clock and loop.** The simulator steps through simulated time one hour at a time. For each hour it draws each account's planned payments from its persona's hourly rates (Poisson), adds gang actions, sorts them by minute, and executes them in order. A payment larger than the sender's balance is shrunk to the balance or skipped; balances never go negative.

**Accounts (tunable).**

| Persona | Share | Money in | Money out |
| --- | --- | --- | --- |
| Student | 25% | Pocket money ₹2,000–8,000 a month from a parent | Canteen ₹20–200, recharges ₹199–599, friends ₹50–500 |
| Salaried | 35% | Salary ₹25,000–1,20,000 on the 1st | Rent, groceries, EMIs, transfers to family |
| Shopkeeper | 15% | 30–150 customer payments a day, ₹20–2,000 each | Weekly supplier payments, own withdrawals |
| Elderly | 15% | Pension ₹10,000–40,000 a month | Bills, medicine, family |
| Merchant | 10% | Payments from people (canteens, groceries, telecom, utilities, shops) | Settlement to its own bank account weekly |

Cash withdrawals are payments to a sink account per bank (`CASH_A` … `CASH_H`, channel `ATM_CASHOUT`), so every rupee's path ends somewhere the tracer can see.

**Innocent look-alikes (tunable).** Shopkeepers forwarding the day's takings to a supplier within hours; festival and society collections (many small payments in, one large payment out); group bill-splits; salary-day bursts of transfers to family. Together they number at least as many accounts as the mules.

**Gangs.** Each gang moves through four states: recruit mules → run a campaign → layer the money → cash out. Gangs start campaigns throughout the period, so new mules keep appearing.

| Scam type | Victims | Amount stolen (tunable) |
| --- | --- | --- |
| Digital arrest | Mostly elderly, some salaried | ₹50,000–10,00,000, in 1–3 payments |
| Investment | Salaried | ₹10,000–5,00,000, in several instalments over days |
| Job | Students and salaried | ₹2,000–50,000, many small "fees" |

Mules come from three sources: students lured with a 1–3% commission (keep their old activity), sold or rented accounts (owner's normal activity fades), and dormant accounts that suddenly wake up. An L1 mule receives victim money and forwards it to 2–4 L2 mules; L2 mules forward to a cash-out (ATM sink or a high-value merchant). Rings deliberately span several banks.

**Difficulty dial (tunable).**

| Knob | Level 1 | Level 2 | Level 3 | Level 4 | Level 5 |
| --- | --- | --- | --- | --- | --- |
| Camouflage: share of normal persona activity a mule keeps | 0% | 25% | 50% | 75% | 100% |
| Forwarding delay, median | 10 min | 1 h | 4 h | 12 h | 36 h |
| Hops from L1 to cash-out | 1 | 2 | 2–3 | 3 | 3–4 |
| Split sizes | Round ₹50,000 chunks | ₹10,000–20,000 | Uneven ₹5,000–15,000 | Uneven, under ₹10,000 | Uneven, under ₹5,000 |
| Mule account age | Under 7 days | Under 30 days | Mixed | Mostly over 180 days | Mostly over 1 year or dormant |

**Ground truth.** Every gang payment records which scam case its money belongs to. The taint ledger stores, after each payment, how much of each case's money each account holds. Mules spend their own (clean) money on normal life and forward case money first. The ledger must conserve money: for every case, the stolen amount = held in accounts + cashed out, at every point in time.

**Complaints (tunable).** Each scam payment's victim reports it with probability 0.7, after a delay drawn from a log-normal with median 6 hours, clipped to 1–72 hours.

## Graph snapshot and features

At each checkpoint `c` (every hour), the snapshot holds payments with `c − 7 days < ts ≤ c`. Nodes are accounts active in the window; directed edges `src → dst` carry count, total amount (log), and first and last time relative to `c`. Nothing after `c` is ever read.

| Feature | Definition |
| --- | --- |
| `in_count_24h`, `out_count_24h` | Payments received / sent in the last 24 h |
| `in_amt_24h`, `out_amt_24h` | Rupees received / sent in the last 24 h (log) |
| `in_amt_7d`, `out_amt_7d` | Same over 7 days |
| `pass_through_24h` | `out_amt_24h / max(in_amt_24h, ₹1)` |
| `dwell_median_min` | Median minutes between a payment in and the next payment out, last 7 days |
| `new_senders_24h` | Senders in the last 24 h never seen in the 30 days before |
| `uniq_cp_7d` | Unique counterparties, 7 days |
| `fan_in_7d`, `fan_out_7d` | Unique senders / receivers, 7 days |
| `night_share_7d` | Share of payments between 00:00 and 05:00 |
| `round_share_7d` | Share of amounts that are multiples of ₹1,000 |
| `account_age_days` | Days since the account opened |
| `dormant_days_before` | Longest gap with no activity in the 90 days before the window |
| `cross_bank_share_7d` | Share of counterparties at other banks |
| `balance_ratio` | Balance now / average balance over 30 days |

## Models

**Splits (for a 45-day dataset).** Days 1–24 train, 25–30 validation, 31–45 test. Rings are split 70/30 into train rings and test rings; checkpoints of test-ring accounts are dropped from training. Scale the day boundaries in proportion for other lengths.

**Labels.** An account is positive (mule L1, mule L2 or cash-out) at checkpoints after its first scam-money receipt. Its checkpoints before recruitment are left out of training and evaluation. Victims and gang accounts are not positive.

**MuleGraph (tunable).** GraphSAGE in PyTorch Geometric: 2 layers, hidden size 64, output 32, mean aggregation, run separately over incoming and outgoing edges and concatenated. Loss: binary cross-entropy with `pos_weight` = negatives / positives; Adam, learning rate 0.001; up to 100 epochs, early stopping after 10 without a gain in validation PR-AUC. Train on one snapshot per 6 hours of the training window. The GNN is trained on the first 60% of the training days; XGBoost is then trained on the GNN's 32-number embeddings plus the features, from the last 40%, so it never sees embeddings the GNN memorised. XGBoost: max depth 6, 400 trees, learning rate 0.05, `scale_pos_weight` = negatives / positives, metric `aucpr`.

**Per-account baseline.** The same XGBoost settings on the features only.

**Rules baseline (tunable).** Four checks, each 0 or 1: R1 pass-through ≥ 0.8 with dwell ≤ 60 min; R2 ≥ 5 new senders in 24 h; R3 dormant ≥ 90 days, then ≥ ₹50,000 in within 24 h; R4 fan-out ≥ 4 in 24 h with round amounts. Score = (R1 + R2 + R3 + R4) / 4, ties broken by `in_amt_24h`.

## Alert queue rule

One implementation in `mulegraph/queue.py`, used by metrics, the API and replay.

```python
def queue_at(checkpoint, scores, already_alerted, closed, budget=50):
    day_start = checkpoint.floor("D")
    today = scores[(scores.ts > day_start) & (scores.ts <= checkpoint)]
    best = today.groupby("account_id").score.max()
    best = best.drop(labels=already_alerted | closed, errors="ignore")
    return best.nlargest(budget)  # the day's running queue
```

`already_alerted` = accounts in any earlier day's final queue; `closed` = accounts marked FROZEN or FALSE. At midnight the day's queue is final. Detection time = the first checkpoint at which an account is in the queue.

## Explanations

SHAP TreeExplainer on the XGBoost model. The 32 embedding numbers are summed into one factor, "network pattern", phrased as "Connected to accounts that behave like mules". The top 5 factors by absolute SHAP value are kept. Each feature has one sentence template filled with the account's values, for example `new_senders_24h` → "Received money from {n} new senders in the last 24 hours" and `pass_through_24h` + `dwell_median_min` → "Sent {p}% of incoming money out within {m} minutes".

## Money tracing

```python
def trace(complaint, payments, balances, scores=None, rule="fifo", max_hops=4, window=timedelta(days=7)):
    as_of = complaint.reported_at
    start = complaint.dst_account, complaint.ts, complaint.amount
    # frontier holds (account, tainted_amount, since_ts, hop)
    # for each account, walk its out-payments with since_ts < ts <= min(as_of, since_ts + window)
    # FIFO: an account's out-payments spend its in-payments in arrival order;
    #       the tainted share of each out-payment is the part drawn from tainted inflow
    # proportional: each out-payment carries tainted_held / balance of the amount
    # payments to CASH_* sinks add to lost_to_cashout and stop
    # if scores given and an account has > 10 out-payments, expand highest-score receivers first
    # stop at max_hops; what remains held is the freeze list
    return TraceResult(edges, freeze_list, lost_to_cashout, untraced)
```

Freeze list rows: account, bank, tainted amount held at `as_of`, recoverable = min(tainted held, balance at `as_of`). Accuracy = share of the stolen amount whose location at `as_of` (account or cash-out) matches the taint ledger.

## Experiments

| ID | Setup | Output |
| --- | --- | --- |
| E1 | Level 3; all three methods; test window | PR-AUC, caught within 24 h, caught by end, median detection delay |
| E2 | Levels 1–5; each method retrained per level | The same four numbers per level |
| E2x | Train on level 3, test on level 5 | The same four numbers |
| E3 | All test complaints; FIFO and proportional | Tracing accuracy, recoverable amount found, time per trace |
| E3b | The same complaints with reporting delay set to 1, 6, 24 and 72 h | Recoverable amount per delay |
| E4 | Per bank: its own accounts, every payment touching them, outside counterparties as bare nodes; train and score per bank; budget split by bank size | Caught within 24 h vs central; rings no single bank fully sees |
| E5 | AMLworld HI-Small; an account is positive if it took part in any laundering transaction | PR-AUC for all three methods |
| E6 (P2) | Retrain with investigator FROZEN/FALSE labels | Change in E1 numbers |
