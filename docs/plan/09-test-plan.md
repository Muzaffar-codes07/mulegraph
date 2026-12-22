# 09 Test plan

> Copied from the planning document on 22 December 2026. For current tasks and status, use the GitHub issues. Known corrections are in [README.md](README.md).

Three things must never be wrong in MuleGraph: the simulator's money must add up, the models must never see the answer key, and the demo must run with the network off. The tests below are built around those three. Bhanu owns this tab and report chapter 6; every owner writes the tests for their own code in the same pull request as the code.

## Test levels

| Level | Tool | Runs on | Where | What it covers |
| --- | --- | --- | --- | --- |
| Unit | pytest | every push (CI) | `tests/sim`, `tests/features`, `tests/queue`, `tests/trace` | One function at a time on the toy dataset (200 accounts, 1 gang, seed 42) |
| Property | pytest + Hypothesis | every push | `tests/sim/test_properties.py` | Invariants that must hold for any seed and level: balances never negative, taint conserved, complaints after their payment |
| Leakage | pytest | every push | `tests/test_no_truth_leak.py` | No module outside `mulegraph/eval/`, `mulegraph/truth.py` and `api/app/routers/results.py` imports `truth` or reads `*_truth` / `taint_ledger` |
| Model sanity | pytest, marked `slow` | before each merge to `main` that touches `models/` | `tests/models` | Beats random on toy data; scores complete for every checkpoint; same seed, same scores |
| API | pytest + FastAPI `TestClient` against a test PostgreSQL | every push | `tests/api` | Every endpoint, roles, audit log, error codes |
| Frontend unit | Vitest + React Testing Library | every push | `web/src/**/*.test.tsx` | Components on fixture JSON: queue rows, reason list, case buttons, Sankey, freeze list |
| End to end | Playwright | weekly, and before each review | `web/e2e/` | The demo path in a real browser against `make demo` |
| Performance | `scripts/perf_check.py` | weekly from week 8 | local | NFR timings on level 3 data |
| Demo rehearsal | checklist below | weeks 10 and 11 | demo laptop | The whole demo, offline, timed |

## Key tests

| Test | Checks | Requirement |
| --- | --- | --- |
| `test_toy_dataset_schema` | Every Parquet file has the columns and types in 06 Protocol and data | FR-SIM-01 |
| `test_balances_never_negative` | No account balance below 0 at any time, any level | FR-SIM-03 |
| `test_taint_conservation` | For every scam case, money in = held + forwarded + cashed out, to the paisa | FR-SIM-08 |
| `test_layering_paths` | Every scam rupee reaches cash-out or is still held; hop counts match the level | FR-SIM-06 |
| `test_mule_prevalence` | Mules are 1.5–2% of accounts, in 60–80 rings, at least 15 rings in the test days | FR-SIM-05 |
| `test_lookalike_count` | Innocent look-alikes ≥ mules | FR-SIM-04 |
| `test_dial_monotonic` | Camouflage, delay and hops rise from level 1 to 5 | FR-SIM-10 |
| `test_complaints_after_payment` | Every complaint is 1–72 h after its payment; about 70% of victims report | FR-SIM-09 |
| `test_no_truth_leak` | Import scan plus SQL scan for truth tables outside the allowed modules | NFR-04 |
| `test_features_no_future_data` | A feature at checkpoint t uses only payments with `ts ≤ t` | FR-ML-02 |
| `test_snapshot_window` | The graph at t holds exactly the edges from the 7 days before t | FR-ML-01 |
| `test_label_timing` | An account is positive only from its first scam-money receipt | FR-ML-05 |
| `test_ring_split_disjoint` | No ring id appears in both train and test | FR-ML-06 |
| `test_model_beats_random` | Toy PR-AUC of the hybrid > 3 × the mule rate | FR-ML-03 |
| `test_scores_complete` | One score per account per checkpoint per model; ranks 1..N | FR-ML-07 |
| `test_queue_rule` | `queue_at` returns 50, skips accounts already alerted, frozen or false | FR-AQ-01 |
| `test_rules_on_toy`, `test_per_account_model` | Baselines produce scores in the same format | FR-BL-01, FR-BL-02 |
| `test_fifo_on_toy_case` | A hand-worked 3-hop case: FIFO amounts match the expected table | FR-TR-02 |
| `test_trace_respects_as_of` | No payment after `reported_at` appears in a trace | FR-TR-01 |
| `test_freeze_list_amounts` | Freeze list amounts = balance held now, never more than the traced amount | FR-TR-04 |
| `test_proportional_on_toy_case` | Same toy case, proportional rule | FR-TR-03 |
| `test_auth_roles` | Investigator cannot call admin routes (403); bad password gives 401 | FR-UI-01 |
| `test_case_actions_audit` | Freeze, False alarm and Note each write one `audit_log` row | FR-UI-04 |
| `test_replay_ws` | Replay sends clock, payment and queue messages in time order; pause and resume work | FR-UI-07 |
| `AlertQueue.test.tsx`, `ReasonList.test.tsx`, `CaseActions.test.tsx`, `TraceView.test.tsx` | Components render fixtures and call the right endpoint | FR-UI-02..06 |
| `demo.spec.ts` (Playwright) | Login → queue → account → freeze → trace → replay → results with no console errors | Demo script |

The 02 SRS tab lists the full FR and NFR set; each row there names its test in "Verified by".

## Coverage and performance targets

- Python line coverage ≥ 70% for `mulegraph/sim`, `features`, `trace` and `queue.py`; the API ≥ 60%. Coverage is reported, not gated, until week 9.
- `perf_check.py` on level 3: alert queue < 1 s, account graph < 2 s, trace < 3 s, replay at 1 h per 5 s without dropped messages (NFR-01).
- `docker compose up` to a usable login page in under 2 minutes on the demo laptop (NFR-08).

## Bug handling

- Every bug becomes a GitHub issue with the steps, the dataset level and a screenshot.
- The fix comes with a test that fails before it and passes after.
- From 1 Feb (feature freeze) only bug fixes and report work are merged.

## Demo rehearsal checklist

- [ ] Wi-Fi off; `make demo` starts from cold in under 2 minutes
- [ ] Level 3 loaded; admin reset clears case data
- [ ] Log in as `priya`; queue shows 50 rows for the demo day
- [ ] Account view graph opens in under 2 s and reasons read as sentences
- [ ] Freeze writes to the history list
- [ ] Trace the prepared complaint; Sankey and freeze list match the rehearsed numbers; PDF exports
- [ ] Replay runs one day at demo speed without stalling; reveal toggle works
- [ ] Results page shows E1 to E5 from stored JSON
- [ ] Backup video on the laptop and on a USB stick
- [ ] Each speaker's part timed; total under the review slot
