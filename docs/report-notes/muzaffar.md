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
