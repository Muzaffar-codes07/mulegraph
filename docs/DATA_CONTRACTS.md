# MuleGraph Data Contracts

Source of truth: `06 Protocol and data` in technical documentation, enforced in code by [mulegraph/io.py](file:///c:/Users/Saharsha/Downloads/Projects/mulegraph/mulegraph/io.py) and [mulegraph/truth.py](file:///c:/Users/Saharsha/Downloads/Projects/mulegraph/mulegraph/truth.py).

## Global Conventions

- **Money:** Integer paise (`int64`). Never floats. Formatted as INR with Indian grouping in the UI.
- **Time:** Naive IST simulated timestamps (`timestamp[us]`, no timezone), starting `2026-06-01T00:00:00`.
- **IDs:**
  - Accounts: `A000001` … `A999999` or cash sinks `CASH_A` … `CASH_H` (regex `^(A\d{6}|CASH_[A-H])$`)
  - Payments: integer `txn_id` (`int64`), starting at `1`
  - Banks: `A` through `H` (displayed as `Bank A` … `Bank H`)
  - Rings: `R001` … (`^R\d{3,}$`)
  - Scam cases: `S0001` … (`^S\d{4,}$`)
  - Complaints: `C0001` … (`^C\d{4,}$`)
- **Format:** Parquet files under `data/sim/level{L}_seed{S}/` (or `data/sim/toy_seed{S}/`), plus `meta.json`.
- **Ground-truth isolation:** `accounts_truth`, `payments_truth`, and `taint_ledger` are handled exclusively via `mulegraph/truth.py`. Only `mulegraph/sim/` may write them; only `mulegraph/eval/` and `api/app/routers/results.py` may read them (enforced by `tests/test_no_truth_leak.py`).

## Simulator Output Tables

### Public Tables (`mulegraph/io.py`)

| File | Column | Type | Constraints |
| --- | --- | --- | --- |
| `accounts.parquet` | `account_id` | string | PK, `ACCOUNT_ID` |
| | `bank_id` | string | `A`..`H` |
| | `persona` | string | `student`, `salaried`, `shopkeeper`, `elderly`, `merchant`, `cash_sink` |
| | `opened_at` | timestamp[us] | naive IST |
| | `initial_balance_paise` | int64 | `>= 0` |
| `payments.parquet` | `txn_id` | int64 | PK |
| | `ts` | timestamp[us] | naive IST |
| | `src_account` | string | `ACCOUNT_ID` |
| | `dst_account` | string | `ACCOUNT_ID` |
| | `amount_paise` | int64 | `> 0` |
| | `channel` | string | `P2P`, `P2M`, `SALARY`, `PENSION`, `ATM_CASHOUT` |
| | `src_bank` | string | `A`..`H` |
| | `dst_bank` | string | `A`..`H` |
| `complaints.parquet` | `complaint_id` | string | PK, `COMPLAINT_ID` |
| | `victim_account` | string | `ACCOUNT_ID` |
| | `txn_id` | int64 | references `payments.txn_id` |
| | `amount_paise` | int64 | `> 0` |
| | `reported_at` | timestamp[us] | naive IST, `ts + [1h, 72h]` |
| `meta.json` | `level`, `seed`, `start_ts`, `end_ts`, `n_accounts`, `n_payments`, `n_rings`, `git_commit` | JSON | exact key set |

### Ground-Truth Tables (`mulegraph/truth.py`)

| File | Column | Type | Constraints |
| --- | --- | --- | --- |
| `accounts_truth.parquet` | `account_id` | string | PK, `ACCOUNT_ID` |
| | `role` | string | `normal`, `lookalike`, `victim`, `mule_l1`, `mule_l2`, `cashout`, `gang` |
| | `ring_id` | string (nullable) | `RING_ID` |
| | `recruited_at` | timestamp[us] (nullable) | naive IST |
| | `first_scam_in_at` | timestamp[us] (nullable) | naive IST |
| `payments_truth.parquet` | `txn_id` | int64 | PK |
| | `scam_case_id` | string (nullable) | `SCAM_CASE_ID` |
| `taint_ledger.parquet` | `scam_case_id` | string | `SCAM_CASE_ID` |
| | `account_id` | string | `ACCOUNT_ID` |
| | `txn_id` | int64 | references `payments.txn_id` |
| | `ts` | timestamp[us] | naive IST |
| | `amount_in_paise` | int64 | `>= 0` |
| | `amount_out_paise` | int64 | `>= 0` |
| | `held_after_paise` | int64 | `>= 0` |

### Taint Conservation Invariant

For every `scam_case_id`, at every timestamp `t`:
- `total_stolen = sum(amount_in_paise for victim -> first hop)`
- `total_held_in_non_sink_accounts + total_held_in_cash_sinks == total_stolen` (exact to the paisa).

## Pipeline Tables (`mulegraph/io.py`)

- `features.parquet`: `checkpoint_ts`, `account_id`, plus the 18 float64 columns in `FEATURE_COLUMNS`.
- `scores.parquet`: `model` (`mulegraph`/`per_account`/`rules`), `checkpoint_ts`, `account_id`, `score` (`float32`).
- `explanations.parquet`: `model`, `checkpoint_ts`, `account_id`, `factors` (JSON list of `{feature, value, shap}`), `text`.
