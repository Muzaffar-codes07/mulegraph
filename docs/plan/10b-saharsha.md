# Saharsha: simulator and backend

> Copied from the planning document on 22 December 2026. For current tasks and status, use the GitHub issues. Known corrections are in [README.md](README.md).

**Goal.** Build the world MuleGraph is tested in and the server everything runs on. The simulator is the project's foundation: if its money does not add up or its mules are too easy to spot, every result above it is worthless. You also own replay end to end, server and React page, so you finish the project having built a full stack slice yourself.

**Machine.** No GPU is needed for any of your work. The simulator runs on CPU; level 3 (20,000 accounts, 45 days) should finish in under 15 minutes.

## Learn first (weeks 1–2)

- NumPy random generators (`numpy.random.default_rng`, Poisson and log-normal draws) and building DataFrames from lists, not row by row.
- FastAPI user guide: path and query parameters, dependencies, security with OAuth2 and JWT, WebSockets.
- SQLAlchemy 2.0 ORM tutorial and the Alembic tutorial.
- React docs: "Quick start", `useState`, `useEffect` (enough for the replay page).
- NPCI UPI product statistics and the RBI annual report's fraud section: the numbers you calibrate against and cite in chapter 2.

## You own

`mulegraph/sim/`, `mulegraph/io.py`, `configs/sim/level1.yaml` … `level5.yaml`, `api/` (all routers, auth, loader, replay, Alembic), `web/src/pages/Replay.tsx` and its components, `docker-compose.yml`, `Makefile`, CI, and the tests under `tests/sim` and `tests/api`.

## Interfaces you produce

```python
# mulegraph/sim/config.py, world.py
@dataclass
class SimConfig:
    level: int; seed: int = 42; days: int = 45; n_accounts: int = 20_000; n_banks: int = 8
    start: str = "2026-06-01"            # naive IST
    @classmethod
    def from_yaml(cls, path: Path) -> "SimConfig": ...
class World:
    def __init__(self, cfg: SimConfig): ...
    def run(self) -> SimOutput: ...
@dataclass
class SimOutput:
    accounts: pd.DataFrame; payments: pd.DataFrame; complaints: pd.DataFrame
    accounts_truth: pd.DataFrame; payments_truth: pd.DataFrame; taint_ledger: pd.DataFrame
    meta: dict
    def write(self, out_dir: Path) -> None   # Parquet + meta.json, schemas as 06

# mulegraph/io.py
def read_dataset(path: Path) -> Dataset   # accounts, payments, complaints, meta; never truth
```

Command line: `python -m mulegraph.sim run --level 3 --seed 42` writes `data/sim/level3_seed42/`; `--toy` writes 200 accounts and 1 gang to `data/sim/toy_seed42/`. Loader: `python -m api.app.loader --level 3` (`make load LEVEL=3`).

**API.** Every REST endpoint and the replay WebSocket in 06 Protocol and data, with roles enforced by a FastAPI dependency and every case action written to `audit_log` in the same transaction. The trace router calls Muzaffar's `trace()` and returns its `TraceResult` as JSON; export renders the freeze request with WeasyPrint from Bhanu's HTML template.

**Replay.** `api/app/replay.py` streams the day's stored payments in time order and, at each simulated hour, the queue from `mulegraph.queue.queue_at`. Messages: `clock`, `payment`, `queue`, `end`; the client sends `pause`, `resume`, `speed`. The page `Replay.tsx` uses a `useReplaySocket(day, speed)` hook, a payment ticker and a small sigma network that highlights flows from accounts already in the queue. Truth appears only after `end`, behind the reveal toggle, from the results router.

## Interfaces you consume

- `mulegraph.queue.queue_at` and `mulegraph.trace.trace` (Muzaffar), scores and explanations Parquet files (Muzaffar).
- JSON fixtures in `web/src/api/fixtures/` (Bhanu): your responses must match their shapes.

## Week by week

| Wk | Dates | Task (backlog) | Files | Done when |
| --- | --- | --- | --- | --- |
| 1 | 15–21 Dec | Repo, CI, Docker skeleton (B01); data contracts (B02); toy dataset (B03) | `pyproject.toml`, `.github/`, `docker-compose.yml`, `sim/`, `io.py` | CI green; `make toy` writes every file; `test_toy_dataset_schema`, `test_taint_conservation` pass |
| 2 | 22–28 Dec | Personas, banks, balances, look-alikes (B06) | `sim/personas.py`, `sim/banks.py`, `sim/lookalikes.py` | `test_balances_never_negative`, `test_persona_mix`, `test_lookalike_count` pass |
| 3 | 29 Dec–4 Jan | Gangs, recruitment, layering, ledger, complaints: sim v1 (B09) | `sim/gangs.py`, `sim/ledger.py`, `sim/complaints.py` | `test_layering_paths`, `test_mule_prevalence`, `test_complaints_after_payment` pass; level 3 handed to Muzaffar |
| 4 | 5–11 Jan | Schema, migrations, loader, alerts and accounts endpoints (B12) | `api/app/models.py`, `alembic/`, `loader.py`, `routers/alerts.py`, `accounts.py` | `make load LEVEL=3` works; `GET /alerts` returns 50 rows; Bhanu on the real API |
| 5 | 12–18 Jan | Login with roles, case actions, audit log (B15); chapter outline (B18) | `auth.py`, `routers/cases.py` | `test_auth_roles`, `test_case_actions_audit` pass |
| 6 | 19–25 Jan | Difficulty dial, sim v2 frozen, levels 1–5 (B19); NPCI calibration (B20); trace and complaints endpoints (B21) | `configs/sim/`, `notebooks/calibration.ipynb`, `routers/trace.py`, `complaints.py` | `test_dial_monotonic` passes; calibration within 20%; `POST /trace` under 3 s |
| 7 | 26 Jan–1 Feb | Replay WebSocket and replay page (B24) | `replay.py`, `web/src/pages/Replay.tsx` | `test_replay_ws` passes; the queue fills during replay |
| 8 | 2–8 Feb | Demo Docker build; admin level switch and reset (B29) | `docker-compose.yml`, `routers/admin.py` | `make demo` works with Wi-Fi off |
| 9 | 9–15 Feb | Chapter 3, your parts of 2, 4 and 5; coverage and performance (B33) | `docs/report/`, `scripts/perf_check.py` | NFR-01 and NFR-08 met; drafts reviewed |
| 10 | 16–22 Feb | Dry run 1; fixes |  | Your rehearsal items ticked |
| 11 | 23–26 Feb | Final dry run; buffer |  | Demo given |
| stretch | after B35 | Kafka streaming in place of replay (B39) | `stream/` | Only if B35 is done |

## Watch out for

- **Money must add up.** Store amounts as paise (`int64`), never floats. Run `test_taint_conservation` on every level, not just the toy.
- **Too-easy mules.** If Muzaffar's level-3 PR-AUC is above 0.98, look first at what makes mules unique in your data: round amounts, brand-new accounts, perfect timing. Add noise there.
- **Speed.** Build each hour's payments as arrays and append one DataFrame per day; row-by-row `pandas` appends will take hours on 1–2M payments.
- **Truth stays separate.** Truth and the ledger are written to their own files and tables; the investigator endpoints never join them. `test_no_truth_leak` scans your routers too.
