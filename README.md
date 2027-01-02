# MuleGraph

MuleGraph finds money-mule accounts in a simulated UPI-style payment network, and traces stolen money through them.

**Research question:** does looking at how money flows between accounts find mule networks that per-account checks miss, and how much is lost when each bank sees only its own customers?

All data is synthetic. No real UPI or bank data is used anywhere in this project.

**Status:** skeleton. The data contracts, the API's `/health` check and the CI checks work. The simulator, models, tracing and screens are not built yet, so `make toy`, `make pipeline`, `make experiments` and `make load` fail until they are.

**Where to start:** [issue #7](https://github.com/Muzaffar-codes07/mulegraph/issues/7) lists every task in order, and the [project board](https://github.com/users/Muzaffar-codes07/projects/3) shows who is doing what. AI tools follow [AGENTS.md](AGENTS.md).

## Set up

You need Python 3.11 or 3.12, [uv](https://docs.astral.sh/uv/), Node 24, Docker Desktop and GNU Make (`winget install astral-sh.uv ezwinports.make` on Windows).

```powershell
uv venv --python 3.11
.venv\Scripts\activate
uv pip install -e ".[ml,api,dev]"
copy .env.example .env      # then set your own JWT_SECRET
docker compose up --build
```

| What | Where |
|---|---|
| API | http://localhost:8000/health, and http://localhost:8000/docs for every endpoint |
| Database, from your own machine | `localhost:5434`, user and password `mule` |
| Web app | http://localhost:8080 |
| Web app while you edit it | `cd web`, `npm ci`, `npm run dev`, then http://localhost:5173 |

Apply database migrations with `docker compose run --rm api alembic upgrade head`.

Run every check with `make test`. CI runs the same checks, plus type checking and linting for the web app.

## Data we didn't make

Experiment E5 also tests the methods on AMLworld HI-Small, a public dataset of made-up bank payments. It isn't in this repo. To get it (476 MB) and run E5:

```
python scripts/get_amlworld.py
python -m mulegraph.eval E5
```

- **Source:** [IBM Transactions for Anti Money Laundering](https://www.kaggle.com/datasets/ealtman2019/ibm-transactions-for-anti-money-laundering-aml) on Kaggle
- **Licence:** [CDLA-Sharing-1.0](https://cdla.dev/sharing-1-0/)
- **Citation:** E. Altman, J. Blanuša, L. von Niederhäusern, B. Egressy, A. Anghel and K. Atasu. "Realistic Synthetic Financial Transactions for Anti-Money Laundering Models." NeurIPS 2023, Datasets and Benchmarks. [arXiv:2306.16424](https://arxiv.org/abs/2306.16424)

## Who owns what

| Folder | What goes there | Owner |
|---|---|---|
| `mulegraph/sim/`, `configs/sim/` | Simulator and difficulty levels | Saharsha |
| `mulegraph/features/`, `models/`, `score/`, `trace/`, `eval/` | Features, MuleGraph model, scoring, tracing, experiments | Muzaffar |
| `mulegraph/models/rules.py`, `per_account.py`, `mulegraph/explain/` | Baselines and plain-English reasons | Bhanu |
| `api/` | API, database, replay | Saharsha |
| `web/` | Web app (Saharsha owns the replay page) | Bhanu |
| `mulegraph/io.py`, `mulegraph/truth.py` | Data contracts | All three |

The design is in [docs/specs](docs/specs/2026-12-14-mulegraph-design.md). Keep notes for the report in `docs/report-notes/<name>.md`.

## Rules

- **Money is integer paise.** Times are simulated IST, with no timezone attached.
- **Data contracts are frozen on 21 December 2026.** Changing `mulegraph/io.py` or `mulegraph/truth.py` after that needs approval from all three of us.
- **Ground truth stays out of the models.** Only `mulegraph/eval/` and the API's results router may read who the mules are. `tests/test_no_truth_leak.py` fails the build otherwise.
- **Work on a branch** named `<name>/<topic>`, and open a pull request. It needs one approval from another member, and green CI.
- **Never commit** `data/`, `mlruns/`, `.env`, or model files over 50 MB. Do commit `results/*.json`.
- **No co-author lines in commits.** `.claude/settings.json` turns them off for Claude Code. If you use another tool that adds them, turn them off there too.
