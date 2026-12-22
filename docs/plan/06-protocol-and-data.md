# 06 Protocol and data

> Copied from the planning document on 22 December 2026. For current tasks and status, use the GitHub issues. Known corrections are in [README.md](README.md).

These are the contracts the three owners build against; they are frozen on 21 Dec, and any later change needs a pull request that all three approve. Money is integer paise and times are simulated IST datetimes (see Conventions on the Overview tab).

## Simulator output files

One folder per dataset, `data/sim/level{L}_seed{S}/`, all Parquet.

| File | Columns | Who may read it |
| --- | --- | --- |
| `accounts` | `account_id` str, `bank_id` str, `persona` {student, salaried, shopkeeper, elderly, merchant, cash_sink}, `opened_at` ts, `initial_balance_paise` int64 | Everyone |
| `payments` | `txn_id` int64, `ts` ts, `src_account` str, `dst_account` str, `amount_paise` int64, `channel` {P2P, P2M, SALARY, PENSION, ATM_CASHOUT}, `src_bank` str, `dst_bank` str | Everyone |
| `complaints` | `complaint_id` str, `victim_account` str, `txn_id` int64, `amount_paise` int64, `reported_at` ts | Everyone |
| `accounts_truth` | `account_id`, `role` {normal, lookalike, victim, mule_l1, mule_l2, cashout, gang}, `ring_id` str?, `recruited_at` ts?, `first_scam_in_at` ts? | Evaluation and results only |
| `payments_truth` | `txn_id`, `scam_case_id` str? | Evaluation and results only |
| `taint_ledger` | `scam_case_id`, `account_id`, `txn_id`, `ts`, `amount_in_paise`, `amount_out_paise`, `held_after_paise` | Evaluation and results only |
| `meta.json` | level, seed, start and end time, account and payment counts, ring count, git commit | Everyone |

## Pipeline output files

| File | Columns |
| --- | --- |
| `features.parquet` | `checkpoint_ts`, `account_id`, one column per feature in 04 TRD |
| `scores.parquet` | `model` {mulegraph, per_account, rules}, `checkpoint_ts`, `account_id`, `score` float32 |
| `explanations.parquet` | `model`, `checkpoint_ts`, `account_id`, `factors` JSON list of `{feature, value, shap}`, `text` str |
| `results/e*.json` | One file per experiment: `{"exp": "e1", "level": 3, "run_id": "…", "rows": [{"model": "mulegraph", "pr_auc": 0.0, "caught_24h": 0.0, "caught_end": 0.0, "delay_median_h": 0.0}]}` |

## Database tables (PostgreSQL)

| Table | Key columns | Notes |
| --- | --- | --- |
| `datasets` | `level` PK, `seed`, `loaded_at`, `active` bool | Exactly one active level |
| `users` | `id` PK, `username` unique, `name`, `role` {investigator, admin}, `password_hash` | Seeded: `priya` (investigator), `admin` |
| `accounts` | (`level`, `account_id`) PK, `bank_id`, `persona`, `opened_at`, `initial_balance_paise` |  |
| `payments` | (`level`, `txn_id`) PK, `ts`, `src_account`, `dst_account`, `amount_paise`, `channel` | Test window plus the 7 days before it; indexes on (`level`, `src_account`, `ts`) and (`level`, `dst_account`, `ts`) |
| `scores` | (`level`, `model`, `checkpoint_ts`, `account_id`) PK, `score` | Top 200 accounts per checkpoint per model only |
| `explanations` | same key as `scores`, `factors` JSONB, `text` | Only for rows in `scores` |
| `complaints` | (`level`, `complaint_id`) PK, `victim_account`, `txn_id`, `amount_paise`, `reported_at` |  |
| `cases` | `case_id` PK, `level`, `account_id`, `status` {NEW, FROZEN, FALSE}, `assigned_to`, `notes` text[], `created_at`, `updated_at` | Unique (`level`, `account_id`) |
| `audit_log` | `id` PK, `user_id`, `action`, `target`, `ts`, `detail` JSONB | Append only |
| `results` | `exp_id` PK, `level`, `body` JSONB | From `results/*.json` |
| `accounts_truth`, `payments_truth` | as in the files | Read only by the `results` router and `/replay/{day}/reveal` |

## REST API

All endpoints except `/auth/login` and `/health` need `Authorization: Bearer <jwt>`. Errors use FastAPI's `{"detail": "…"}` with 400, 401, 403 or 404.

| Method and path | Role | Request | Response |
| --- | --- | --- | --- |
| `POST /auth/login` | none | `{username, password}` | `{access_token, role, name}` |
| `GET /alerts?day=34&model=mulegraph&at=` | any | `at` optional; default end of day | `{day, at, items: [{rank, account_id, bank, persona, score, status, top_reason}]}` |
| `GET /accounts/{id}?at=` | any |  | `{account_id, bank, persona, opened_at, balance_paise, score, status, reasons: [{text, feature, value, shap}], recent_payments: [{txn_id, ts, direction, counterparty, amount_paise}]}` |
| `GET /accounts/{id}/graph?hops=2&at=` | any |  | `{nodes: [{id, bank, score, status, center}], edges: [{src, dst, count, amount_paise, last_ts}]}` (at most 300 nodes) |
| `POST /cases/{account_id}/action` | investigator, admin | `{action: freeze \| false_alarm \| note \| reopen, note?}`; `reopen` is admin only | the case |
| `GET /cases/{account_id}/audit` | any |  | `[{user, action, ts, detail}]` |
| `GET /complaints?before=` | any |  | `[{complaint_id, victim_account, amount_paise, reported_at}]` |
| `POST /trace` | any | `{complaint_id, rule: fifo \| proportional}` | `{trace_id, as_of, stolen_paise, lost_to_cashout_paise, untraced_paise, nodes: [{id, label, hop}], links: [{source, target, amount_paise}], freeze_list: [{account_id, bank, tainted_held_paise, recoverable_paise}]}` |
| `GET /trace/{trace_id}/export?format=pdf` | any | `format`: pdf or csv | file download |
| `GET /results` | any |  | `{e1: {…}, e2: {…}, …}` |
| `GET /replay/{day}/reveal` | admin |  | `{mules: [account_id]}` |
| `POST /admin/level` | admin | `{level}` | `{level}` |
| `POST /admin/reset` | admin |  | `{cases_deleted, audit_deleted}` |
| `GET /health` | none |  | `{status: "ok", level}` |

The web app generates its TypeScript types from `/openapi.json` with `openapi-typescript`, so a contract change shows up as a type error.

## Replay WebSocket

`WS /ws/replay?day=34&speed=5&token=<jwt>`; `speed` = real seconds per simulated hour.

| Direction | Message | When |
| --- | --- | --- |
| server → client | `{"type": "clock", "at": "2026-07-04T10:00:00"}` | Every simulated minute |
| server → client | `{"type": "payment", "ts": "…", "txn_id": 123, "src": "A000123", "dst": "A004567", "amount_paise": 450000, "touches_queue": true}` | Each payment, sampled to at most 30 a second |
| server → client | `{"type": "queue", "at": "…", "items": [{rank, account_id, score, top_reason}]}` | Every simulated hour |
| server → client | `{"type": "end"}` | End of the day |
| client → server | `{"type": "pause"}`, `{"type": "resume"}`, `{"type": "speed", "value": 2}` | On button press |
