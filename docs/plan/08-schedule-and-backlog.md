# 08 Schedule and backlog

> Copied from the planning document on 22 December 2026. For current tasks and status, use the GitHub issues. Known corrections are in [README.md](README.md).

39 work items over 11 weeks: 32 P0, 4 P1 and 3 P2 stretch items. Each item has one owner and a "done when" that is a test or a visible result. Current status is on the GitHub issues, not here; anything P1 not started by 1 Feb is cut. The drawn timeline is in the project plan doc, section Schedule. Week 1 starts Tue 15 Dec 2026.

| ID | Wk | Item | Owner | Depends on | Done when | Pri |
| --- | --- | --- | --- | --- | --- | --- |
| B01 | 1 | Repo, CI, `pyproject.toml`, Docker skeleton | Saharsha | none | CI green; `docker compose up` answers `/health` | P0 |
| B02 | 1 | Data contracts agreed; schemas in `mulegraph/io.py` | All | none | Schema tests pass; three approvals on the pull request | P0 |
| B03 | 1 | Toy dataset: 200 accounts, 1 gang, truth, ledger, complaints | Saharsha | B02 | `make toy` writes every file; `test_toy_dataset_schema`, `test_taint_conservation` pass | P0 |
| B04 | 1 | Snapshots and feature builder on toy data | Muzaffar | B02 | `test_snapshot_window`, `test_features_no_future_data` pass | P0 |
| B05 | 1 | Web shell, login page, alert queue on mock JSON | Bhanu | B02 | Queue shows 50 mock rows | P0 |
| B06 | 2 | Personas, banks, balances, look-alikes | Saharsha | B03 | `test_balances_never_negative`, `test_persona_mix`, `test_lookalike_count` pass | P0 |
| B07 | 2 | GraphSAGE + XGBoost v1 on toy data | Muzaffar | B04 | Trains end to end; `test_model_beats_random` passes | P0 |
| B08 | 2 | Account view: mock 2-hop graph and reasons list | Bhanu | B05 | A 100-node mock graph pans and zooms smoothly | P0 |
| B09 | 3 | Gangs, recruitment, layering, ledger, complaints: simulator v1 | Saharsha | B06 | `test_layering_paths`, `test_mule_prevalence`, `test_complaints_after_payment` pass | P0 |
| B10 | 3 | Train on sim v1: labels over time, time and ring split, MLflow | Muzaffar | B07, B09 | `test_label_timing`, `test_ring_split_disjoint` pass; first numbers logged | P0 |
| B11 | 3 | Rules baseline and per-account XGBoost | Bhanu | B04 | `test_rules_on_toy`, `test_per_account_model` pass; runs in MLflow | P0 |
| B12 | 4 | PostgreSQL schema, migrations, loader, alerts and accounts endpoints | Saharsha | B09 | `make load LEVEL=3` works; `GET /alerts` returns 50 rows | P0 |
| B13 | 4 | Hourly scoring and SHAP for all three models; `queue.py` | Muzaffar | B10, B11 | `test_scores_complete`, `test_queue_rule` pass | P0 |
| B14 | 4 | Web app on the real API with generated types | Bhanu | B12 | Alerts and Account pages show real data: the end-to-end skeleton (11 Jan) | P0 |
| B15 | 5 | Login with roles, case actions, audit log | Saharsha | B12 | `test_auth_roles`, `test_case_actions_audit` pass | P0 |
| B16 | 5 | FIFO trace engine | Muzaffar | B09 | `test_fifo_on_toy_case`, `test_trace_respects_as_of`, `test_freeze_list_amounts` pass | P0 |
| B17 | 5 | Reason templates and case-action UI | Bhanu | B13, B15 | Reasons read as sentences; Freeze, False alarm and Note work | P0 |
| B18 | 5 | Report chapter outlines | All | none | Each owner's outline in `docs/report/` | P0 |
| B19 | 6 | Difficulty dial; simulator v2 frozen; levels 1–5 generated | Saharsha | B09 | `test_dial_monotonic` passes; five datasets shared | P0 |
| B20 | 6 | NPCI calibration notebook | Saharsha | B19 | Ticket size, P2P/P2M split and hour curve within 20% | P1 |
| B21 | 6 | Trace and complaints endpoints | Saharsha | B16 | `POST /trace` returns in under 3 s | P0 |
| B22 | 6 | E1 on level 3 | Muzaffar | B13, B19 | `results/e1.json` committed | P0 |
| B23 | 6 | Trace view: Sankey, freeze list, Freeze all | Bhanu | B21 | `TraceView.test.tsx` passes | P0 |
| B24 | 7 | Replay WebSocket and replay page | Saharsha | B12, B13 | `test_replay_ws` passes; queue fills during replay | P0 |
| B25 | 7 | E2 on levels 1–5 | Muzaffar | B19, B22 | `results/e2.json` committed | P0 |
| B26 | 7 | Proportional rule and score-guided tracing | Muzaffar | B16 | `test_proportional_on_toy_case`, `test_score_guided_order` pass | P1 |
| B27 | 7 | Results page for E1 and E2 | Bhanu | B22 | Charts render from `GET /results` | P0 |
| B28 | 7 | Freeze-request export (PDF, CSV) | Bhanu | B23 | Both files download and open | P1 |
| B29 | 8 | Docker demo build; admin level switch and reset | Saharsha | B24 | `make demo` works with the network off | P0 |
| B30 | 8 | E3 tracing accuracy | Muzaffar | B16, B19 | `results/e3.json` committed | P0 |
| B31 | 8 | E3b golden hour, E4 blind spot, E5 AMLworld, E2x | Muzaffar | B25 | Results JSON for each committed | P1 |
| B32 | 8 | Results page complete; UI polish pass | Bhanu | B30, B31 | Every chart drawn from stored results | P0 |
| B33 | 9 | Coverage target, performance check, bug bash | All | B29 | NFR-01 and NFR-08 met | P0 |
| B34 | 9 | Full report draft | All | B18 | 40–60 pages assembled | P0 |
| B35 | 10 | Two dry runs, backup video, final slides | All | B33 | Rehearsal checklist all ticked | P0 |
| B36 | 11 | Buffer and final review | All | B35 | Demo, presentation and report delivered | P0 |
| B37 | stretch | GNNExplainer on the account graph | Muzaffar | B13 | Important neighbour payments highlighted | P2 |
| B38 | stretch | Learning loop (E6) | Muzaffar | B15, B22 | `results/e6.json` committed | P2 |
| B39 | stretch | Kafka streaming in place of replay | Saharsha | B24 | Live stream feeds the queue | P2 |

Stretch items start only after B35 is done.

## Weekly rhythm

- Sunday: integration meeting (30 minutes). Merge everything green, run `make toy` and the skeleton end to end, write one report-notes entry each.
- Wednesday: 10-minute check-in on blockers in the group chat.
- Before an interim review: the owner of each finished item adds one slide.
