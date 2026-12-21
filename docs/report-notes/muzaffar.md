# Muzaffar: report notes

## Week 1 (15–21 Dec 2026): queue rule, features, snapshots

**Built:** `mulegraph/queue.py` (`queue_at`, `alerted_before`), `mulegraph/features/` (`account_features`, `snapshot`, and `python -m mulegraph.features build`), and `mulegraph/models/base.py` (`Checkpoint`, `BaseScorer`).

**Decisions made while building:**

- **A day's queue runs from just after midnight to the next midnight, inclusive.** The 04 TRD pseudocode finds the day with `checkpoint.floor("D")`, which makes the 00:00 checkpoint start a new, empty queue instead of closing the previous day's. `queue_at` uses `ceil("D") - 1 day` instead. This matches the API's `checkpoint_ts > day_start` filter.
- **Queue ties go to the lower account ID,** so the queue is the same on every run.
- **`already_alerted` is computed by `alerted_before`,** which rebuilds each earlier day's final queue in order. The API and replay must use it too, or their queue will differ from the one the metrics count.
- **Scores use the contract's column name, `checkpoint_ts`.** The pseudocode says `ts`.
- **Features exist only for accounts active in the 7 days up to the checkpoint.** An account with no payments has nothing to score.
- **Dormancy starts at the first payment in the data,** not at "90 days before the window" alone. Without this, every account looked about 63 days dormant at level 3, because the data starts on 1 June. Quiet time before the data starts is missing data, not dormancy.
- **A missing dwell time becomes the full window (10,080 minutes) in the graph.** In `account_features` it stays empty, so the baselines can choose how to treat it.
- **Labels reach the models only through `Checkpoint.labels`,** filled in by evaluation code. Models may not import `mulegraph.truth`.

**Timing on level 3 (20,000 accounts, 1.15M payments, one laptop core):**

- 3.5 s per checkpoint for features, plus about 1.5 s for the graph.
- Every 6 hours over 45 days, for training: about 10 minutes.
- Hourly over 45 days: about 62 minutes, which is over the 60-minute pipeline budget (NFR-07). Scoring only needs hourly checkpoints in the test window (15 days, about 21 minutes). If that is still too slow, update the features incrementally between checkpoints instead of recomputing from scratch.

**Simulator observations to raise with Saharsha** (from his PR #1 data, level 3, 5 Jul 12:00):

- `cross_bank_share_7d` has a median of 0.88 for mules, look-alikes and normal accounts alike. Payees are picked at random, and with 8 banks a random payee is at another bank 7 times out of 8.
- Active mules differ from normal accounts mainly in dwell time (154 vs 701 minutes) and account age (278 vs 645 days). Counterparty counts barely differ, which also follows from random payees.

## Week 2 (22–28 Dec 2026): MuleSAGE and HybridModel (B07)

**Built:** `mulegraph/models/graphsage.py` (`MuleSAGE`, `fit_mulesage`), `mulegraph/models/hybrid.py` (`HybridModel`, `ModelConfig`, `load_config`), and `configs/model.yaml` with the 04 TRD settings.

**Decisions made while building:**

- **"Separately over incoming and outgoing edges, concatenated" is done per layer.** Each layer has one SAGEConv over payments in and one over payments out, each producing half the width. Layer 1 gives 32 + 32 = 64 (the hidden size) and layer 2 gives 16 + 16 = 32 (the embedding). That keeps the embedding at the 32 numbers XGBoost and SHAP expect.
- **Edge attributes are not used yet.** SAGEConv has no edge inputs, and the per-account features already carry amounts and timing.
- **Features are scaled inside the model:** signed log, then the mean and spread of the GNN's training nodes. Counts, rupees and days span several orders of magnitude.
- **The GNN/XGBoost split is by time:** the first 60% of the training time span goes to the GNN, the rest to XGBoost.
- **Training checkpoints are thinned to one per 6 hours inside `fit`,** so the TRD rule holds even if a caller passes hourly checkpoints.
- **Model tests use a small planted world** (`tests/models/conftest.py`): 300 normal accounts and 8 mule rings with known labels, built in the test. CI does not need the simulator.

**Bug found and fixed:** at first the GNN alone scored *below random* on test days (PR-AUC 0.06 against a 0.09 base rate), and the hybrid still passed on the strength of the features. The cause was `dormant_days_before`, which is 0 for every account early in the data. Its training spread was 0, the scaler divided by a tiny number, and later values became about a million. A feature that does not vary in training now keeps scale 1. `test_model_beats_random` now also requires the GNN alone to beat random, so this cannot slip through again.

**Numbers on the planted world** (test days 10–12, base rate 0.088, one laptop core):

| Model | PR-AUC |
|---|---|
| GNN alone, 5 seeds | 0.57–0.70 |
| Hybrid, 3 seeds | 0.98–0.99 |
| XGBoost on features only (rough per-account baseline) | 0.98 |

Fitting the hybrid takes about 2.5 s here; early stopping ends the GNN after 13–17 epochs. The planted rings are easy to spot from features alone, so these numbers say the pipeline works. They say nothing about whether the graph helps; E1 on simulator data answers that.
