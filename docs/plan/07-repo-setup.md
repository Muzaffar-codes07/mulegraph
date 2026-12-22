# 07 Repo setup

> Copied from the planning document on 22 December 2026. For current tasks and status, use the GitHub issues. Known corrections are in [README.md](README.md).

One private GitHub repo, `mulegraph`, holds everything: the Python package, the API, the web app, configs, results and docs. Each person can clone it and reach a working toy pipeline and an empty dashboard on day 1 by following this tab.

## Layout

```
mulegraph/
├─ mulegraph/              Python package (offline pipeline)
│  ├─ sim/                 personas, banks, gangs, dial, ledger, complaints   (Saharsha)
│  ├─ features/            snapshots and per-account features                 (Muzaffar)
│  ├─ models/              graphsage.py, hybrid.py (Muzaffar); rules.py, per_account.py (Bhanu)
│  ├─ score/               hourly scoring + SHAP                              (Muzaffar)
│  ├─ explain/templates.py plain-English reasons                              (Bhanu)
│  ├─ trace/               FIFO, proportional, score-guided                   (Muzaffar)
│  ├─ eval/                experiments E1-E6, metrics                         (Muzaffar)
│  ├─ queue.py             the one alert-queue rule
│  ├─ io.py                Parquet read/write, schemas
│  └─ truth.py             the only module that loads *_truth and the ledger
├─ api/                    FastAPI app (Saharsha)
│  ├─ app/main.py, auth.py, db.py, models.py, schemas.py, loader.py, replay.py
│  ├─ app/routers/         alerts, accounts, cases, complaints, trace, results, admin
│  ├─ alembic/             migrations
│  └─ Dockerfile
├─ web/                    React + Vite + TypeScript (Bhanu; replay page Saharsha)
│  ├─ src/pages/           Login, Alerts, Account, Complaints, Trace, Replay, Results, Settings
│  ├─ src/components/      PaymentGraph, Sankey, ReasonList, CaseActions, ...
│  ├─ src/api/             generated types + fetch helpers
│  └─ Dockerfile
├─ configs/sim/level1.yaml ... level5.yaml, configs/model.yaml
├─ tests/                  pytest (sim, features, queue, trace, api)
├─ notebooks/              calibration and exploration only, never imported
├─ results/                e1.json ... (committed)
├─ data/  mlruns/          git-ignored
├─ docs/specs/  docs/report-notes/  docs/report/
├─ docker-compose.yml  Makefile  pyproject.toml  README.md
└─ .github/workflows/ci.yml
```

## Tools

| Tool | Version | Used for |
| --- | --- | --- |
| Python | 3.11 (3.12 works; not 3.14) | Pipeline and API |
| uv | latest | Virtual env and installs |
| PyTorch + PyTorch Geometric | PyTorch 2.x with CUDA 12 on GPU laptops, CPU build elsewhere; PyG 2.x | GraphSAGE |
| XGBoost, SHAP, scikit-learn, pandas, PyArrow, MLflow | Pinned in `pyproject.toml` | Models, explanations, data, tracking |
| FastAPI, Uvicorn, SQLAlchemy 2, Alembic, psycopg 3, PyJWT, passlib[bcrypt], WeasyPrint | Pinned | API, login, PDF export |
| Node.js | 20 LTS | Web app |
| React, Vite, TypeScript, Mantine, sigma + graphology, Recharts, Vitest, Playwright | Pinned in `package-lock.json` | Dashboard and its tests |
| Docker Desktop | latest, WSL 2 backend | PostgreSQL, API and web for the demo |
| GNU Make | `winget install ezwinports.make` on Windows | Pipeline shortcuts |

## First-time setup (Windows, PowerShell)

```powershell
git clone git@github.com:<team>/mulegraph.git; cd mulegraph
uv venv --python 3.11; .venv\Scripts\Activate.ps1
uv pip install -e ".[ml,api,dev]"            # GPU laptops: install the CUDA build of torch first
python -m mulegraph.sim run --toy --seed 42     # writes data/sim/toy_seed42/
pytest -q                                       # toy-data tests pass
copy .env.example .env                          # then set JWT_SECRET
docker compose up -d db; docker compose run api alembic upgrade head
docker compose up                               # API on :8000, web on :8080
cd web; npm ci; npm run dev                     # web dev server on :5173
```

## Environment variables (`.env`)

| Name | Example | Used by |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql+psycopg://mule:mule@db:5432/mulegraph` | API, loader |
| `JWT_SECRET` | a long random string, never committed | API |
| `DATA_DIR` | `/data` (mounted from `./data`) | Loader, replay |
| `RESULTS_DIR` | `/results` | Loader |
| `VITE_API_URL` | `http://localhost:8000` | Web app |

## Make targets

| Target | Does |
| --- | --- |
| `make toy` | Toy dataset + features + quick train + scores, in about 2 minutes |
| `make pipeline LEVEL=3` | Simulate, build features, train all models, score, explain, run E1 for that level |
| `make experiments` | E2 to E5 (needs all levels and AMLworld) |
| `make load LEVEL=3` | Load one level into PostgreSQL |
| `make test` | ruff, pytest, `npm test` |
| `make demo` | `docker compose up` with the demo data |

## CI (GitHub Actions)

On every push and pull request: (1) Python job: `ruff check`, `ruff format --check`, `pytest -m "not slow"` on the toy dataset with CPU PyTorch; (2) web job: `npm ci`, `tsc --noEmit`, `eslint`, `vitest run`; (3) on `main` only: `docker compose build`. A red CI blocks the merge.

## Repo rules

- `main` is protected: pull requests only, one approving review from another member, CI green.
- Never commit `data/`, `mlruns/`, `.env` or model files over 50 MB; results JSON is committed.
- AMLworld is downloaded by `scripts/get_amlworld.py` into `data/amlworld/`; its licence and citation go in the README.
