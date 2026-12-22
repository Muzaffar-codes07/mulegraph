# 03 Architecture

> Copied from the planning document on 22 December 2026. For current tasks and status, use the GitHub issues. Known corrections are in [README.md](README.md).

MuleGraph is two halves joined by one loader. Offline Python scripts simulate, train, score, explain and evaluate, and write Parquet and JSON files. The online app (PostgreSQL, FastAPI, React, in Docker Compose) loads those files once and only reads them during the demo. The architecture diagram is in Doc, section Architecture and tech stack.

## Components

| Component | Owner | Code | Reads | Writes |
| --- | --- | --- | --- | --- |
| Simulator | Saharsha | `mulegraph/sim/` | `configs/sim/level{1..5}.yaml` | `accounts`, `payments`, `complaints`, `*_truth`, `taint_ledger` (Parquet) |
| Feature builder | Muzaffar | `mulegraph/features/` | `accounts`, `payments` | `features.parquet` per checkpoint; graph snapshots in memory |
| MuleGraph model | Muzaffar | `mulegraph/models/graphsage.py`, `hybrid.py` | features, snapshots, training labels | model files in MLflow |
| Baselines | Bhanu | `mulegraph/models/rules.py`, `per_account.py` | features, training labels | model files in MLflow |
| Scoring + explanations | Muzaffar | `mulegraph/score/` | models, features | `scores.parquet`, `explanations.parquet` |
| Reason templates | Bhanu | `mulegraph/explain/templates.py` | SHAP factors | the `text` column of explanations |
| Alert queue rule | Muzaffar (shared) | `mulegraph/queue.py` | scores, case states | queue per checkpoint (used by eval, API and replay) |
| Trace engine | Muzaffar | `mulegraph/trace/` | `payments`, balances, scores | trace tree + freeze list (returned, not stored) |
| Experiments | Muzaffar | `mulegraph/eval/` | everything, including truth | `results/*.json`, MLflow runs |
| Loader | Saharsha | `api/app/loader.py` | Parquet + results JSON | PostgreSQL tables |
| API | Saharsha | `api/app/` | PostgreSQL | REST + WebSocket |
| Dashboard | Bhanu (replay page: Saharsha) | `web/src/` | API | screens |

## Where things run

| Piece | Runs as | Port |
| --- | --- | --- |
| `db` | `postgres:16` container, volume `pgdata` | 5432 |
| `api` | `python:3.11-slim` container running Uvicorn | 8000 |
| `web` | Vite build served by `nginx:alpine` | 5173 (dev) / 8080 (demo) |
| Offline pipeline | Plain Python in a venv on the host, so CUDA is easy to use | none |
| MLflow | Local file store `mlruns/`; UI with `mlflow ui` when needed | 5000 |

## Offline pipeline order

1. `python -m mulegraph.sim run --level 3 --seed 42` writes `data/sim/level3_seed42/`.
2. `python -m mulegraph.features build --data data/sim/level3_seed42` writes features for every hourly checkpoint.
3. `python -m mulegraph.models train --data … --model all` trains MuleGraph and both baselines and logs to MLflow.
4. `python -m mulegraph.score run --data …` writes scores and SHAP explanations for every test checkpoint.
5. `python -m mulegraph.eval run --exp e1` (and e2, e3, …) writes `results/e1.json` and the rest.
6. `docker compose run api python -m app.loader --data … --results results/` loads one level into PostgreSQL.

`make pipeline LEVEL=3` runs steps 1–5; `make load LEVEL=3` runs step 6.

## Boundaries that must hold

- Ground truth flows only into `mulegraph/eval/` and the API's `results` router. The feature builder, models, scoring, trace engine and investigator endpoints never import the truth loader (enforced by `test_no_truth_leak`).
- The alert queue rule has one implementation, `mulegraph/queue.py`, imported by evaluation, the loader and replay, so metrics and screens always agree.
- The trace engine is a pure function of payments, balances and scores up to `reported_at`; the API wraps it and adds nothing.
