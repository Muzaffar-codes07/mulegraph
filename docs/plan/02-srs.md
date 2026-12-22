# 02 SRS

> Copied from the planning document on 22 December 2026. For current tasks and status, use the GitHub issues. Known corrections are in [README.md](README.md).

This tab lists every requirement MuleGraph must meet, each with an ID that code, tests and the report refer to. P0 must be in the final demo, P1 can be cut if the schedule slips, P2 is a stretch goal. "Verified by" names the test or check in 09 Test plan.

## Functional requirements

| ID | Requirement | Priority | Verified by |
| --- | --- | --- | --- |
| FR-SIM-01 | Generate about 20,000 accounts across 6–8 banks over 30–60 days, about 1–2M payments | P0 | `test_sim_scale` |
| FR-SIM-02 | No account balance ever goes below zero | P0 | `test_balances_never_negative` (property test) |
| FR-SIM-03 | Four personas (student, salaried, shopkeeper, elderly) with family links and persona-specific payment habits | P0 | `test_persona_mix`, manual check of daily curves |
| FR-SIM-04 | Innocent look-alikes at least as many as mules: shop collections, festival pools, bill-splits, salary bursts | P0 | `test_lookalike_count` |
| FR-SIM-05 | Gangs run digital-arrest, investment and job scams, recruit mules throughout the period, and layer money victim → L1 → L2 → cash-out across banks | P0 | `test_layering_paths`, `test_rings_cross_banks` |
| FR-SIM-06 | 1.5–2% of accounts become mules or cash-out; 60–80 rings; at least 15 rings start in the test window | P0 | `test_mule_prevalence` |
| FR-SIM-07 | Difficulty levels 1–5 change camouflage, forwarding delay, hops, split sizes and mule account age as in 04 TRD | P0 | `test_dial_monotonic` |
| FR-SIM-08 | Write `accounts_truth`, `payments_truth` and a taint ledger in which stolen money is conserved | P0 | `test_taint_conservation` |
| FR-SIM-09 | Generate a complaint for each scam payment reported by its victim, 1–72 hours later | P0 | `test_complaints_after_payment` |
| FR-SIM-10 | Same seed and level give byte-identical output files | P0 | `test_determinism` |
| FR-SIM-11 | Ticket size, P2P/P2M split and hour-of-day curve within 20% of the cited NPCI figures | P1 | `notebooks/calibration.ipynb` |
| FR-SIM-12 | A 200-account toy dataset with one gang, same schemas | P0 | `test_toy_dataset_schema` |
| FR-ML-01 | Build an account graph from the last 7 simulated days at every hourly checkpoint | P0 | `test_snapshot_window` |
| FR-ML-02 | Compute the per-account features listed in 04 TRD, using only data before the checkpoint | P0 | `test_features_no_future_data` |
| FR-ML-03 | GraphSAGE embeddings + features into XGBoost give the MuleGraph score | P0 | `test_model_beats_random` |
| FR-ML-04 | Labels as in 04 TRD: positive from first scam-money receipt; pre-recruitment checkpoints excluded | P0 | `test_label_timing` |
| FR-ML-05 | Split by time and by ring; no test ring appears in training | P0 | `test_ring_split_disjoint` |
| FR-ML-06 | Every training and experiment run logged in MLflow with parameters, metrics and model files | P0 | Review of the MLflow store |
| FR-ML-07 | Scores for all 3 methods at every test checkpoint, written to `scores.parquet` | P0 | `test_scores_complete` |
| FR-ML-08 | Top 5 SHAP factors and a plain-English sentence for every scored account in the queue | P0 | `test_explanations_for_alerts` |
| FR-ML-09 | GNNExplainer highlights the most important neighbouring payments | P2 | Manual check |
| FR-BL-01 | Rules baseline gives a 0–1 score from the rule checks in 04 TRD | P0 | `test_rules_on_toy` |
| FR-BL-02 | Per-account XGBoost on the same features, no graph | P0 | `test_per_account_model` |
| FR-AQ-01 | Alert queue follows the running top-50 rule in 04 TRD, the same in metrics, API and replay | P0 | `test_queue_rule` (shared fixture) |
| FR-TR-01 | Trace forward in time from a complaint, up to 4 hops and 7 days, using only payments before `reported_at` | P0 | `test_trace_respects_as_of` |
| FR-TR-02 | FIFO taint rule | P0 | `test_fifo_on_toy_case` |
| FR-TR-03 | Proportional taint rule | P1 | `test_proportional_on_toy_case` |
| FR-TR-04 | Freeze list: account, bank, tainted held, recoverable = min(tainted held, balance); plus amount lost to cash-out | P0 | `test_freeze_list_amounts` |
| FR-TR-05 | Model scores order which branches are expanded first when a node has more than 10 out-payments | P1 | `test_score_guided_order` |
| FR-TR-06 | Export the freeze request as PDF and CSV | P1 | Manual check |
| FR-UI-01 | Login with investigator and admin roles; every write endpoint checks the role | P0 | `test_auth_roles` |
| FR-UI-02 | Alert queue page: day picker, model picker, top 50, status, top reason | P0 | `AlertQueue.test.tsx`, Playwright smoke |
| FR-UI-03 | Account view: profile, recent payments, 2-hop graph, "why flagged" list | P0 | `AccountView.test.tsx` |
| FR-UI-04 | Freeze, False alarm and notes; each writes the audit log with user and time | P0 | `test_case_actions_audit` |
| FR-UI-05 | Trace view: Sankey, freeze list, rule switch, Freeze all | P0 | `TraceView.test.tsx` |
| FR-UI-06 | Replay page: day, speed, start/pause, payment ticker, queue filling, final reveal | P0 | `test_replay_ws`, manual check |
| FR-UI-07 | Results page shows E1–E5 from stored results, including losses | P0 | `Results.test.tsx` |
| FR-UI-08 | Admin switches between loaded levels and resets cases | P0 | `test_admin_reset` |
| FR-EX-01 | E1: MuleGraph vs rules vs per-account XGBoost on level 3 | P0 | `results/e1.json` |
| FR-EX-02 | E2: all methods on levels 1–5, retrained per level | P0 | `results/e2.json` |
| FR-EX-03 | E3: tracing accuracy of FIFO against the taint ledger | P0 | `results/e3.json` |
| FR-EX-04 | E3b golden hour, and train-on-3, test-on-5 | P1 | `results/e3b.json`, `results/e2x.json` |
| FR-EX-05 | E4: blind spot, central vs per-bank views | P1 | `results/e4.json` |
| FR-EX-06 | E5: rules, per-account XGBoost and MuleGraph on AMLworld HI-Small | P1 | `results/e5.json` |
| FR-EX-07 | E6: retrain with investigator labels (learning loop) | P2 | `results/e6.json` |

## Non-functional requirements

| ID | Requirement | Verified by |
| --- | --- | --- |
| NFR-01 | Alert queue and account view load in under 1 s on the demo laptop; a trace returns in under 3 s; replay stays smooth at 1 simulated hour per 5 s | `scripts/perf_check.py` |
| NFR-02 | The demo runs with the network switched off | Rehearsal checklist |
| NFR-03 | `docker compose up` to a usable app in under 2 minutes with data already loaded | Rehearsal checklist |
| NFR-04 | Same seed and config give metrics within ±0.01 on a re-run | `test_determinism`, re-run log |
| NFR-05 | Passwords hashed with bcrypt; JWT expires after 8 hours; investigator endpoints never return ground truth | `test_auth_roles`, `test_no_truth_leak` |
| NFR-06 | Plain-English UI, rupees in Indian grouping, usable at 1366 × 768 | Review by a non-team reader |
| NFR-07 | The offline pipeline for one difficulty level (simulate, train, score, explain) finishes in under 60 minutes on a GPU laptop | Pipeline timing log |
| NFR-08 | CI passes on every merge; simulator, queue rule and tracing reach at least 70% line coverage | GitHub Actions |

## Assumptions and constraints

- Real UPI data is private, so all detection results come from simulated data and AMLworld.
- Laptops: two with GPUs (Muzaffar, Bhanu), one without (Saharsha); about 20k accounts train on CPU too.
- No paid cloud services; everything runs locally or on free Colab.
- The final review needs a demo, a presentation and a 40–60 page report.
