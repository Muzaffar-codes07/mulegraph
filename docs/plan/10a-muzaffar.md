# Muzaffar: ML and algorithms

> Copied from the planning document on 22 December 2026. For current tasks and status, use the GitHub issues. Known corrections are in [README.md](README.md).

**Goal.** Build the part that makes MuleGraph more than a dashboard: the graph model that catches mules earlier than per-account checks, and the tracer that says where stolen money sits now. By the final review you should be able to explain, without notes, why GraphSAGE sees what XGBoost alone cannot, why the GNN and XGBoost train on different days, and why every number on the Results page is honest.

**Machine.** Your GPU laptop for training. Use Python 3.11; if PyTorch Geometric will not install on Windows, use WSL 2 Ubuntu or Colab with the same `pyproject.toml`. CI runs your tests on CPU, so every test must pass without a GPU.

## Learn first (weeks 1–2)

- PyTorch Geometric: the official "Introduction by example" and the `SAGEConv` docs.
- Hamilton, Ying and Leskovec, "Inductive Representation Learning on Large Graphs" (NeurIPS 2017): the GraphSAGE paper.
- Altman et al., "Realistic Synthetic Financial Transactions for Anti-Money Laundering Models" (NeurIPS 2023 Datasets track): AMLworld, and how they score GNNs on it.
- XGBoost parameter docs (`scale_pos_weight`, `aucpr`) and the SHAP `TreeExplainer` docs.
- Precision-recall curves for rare classes: why accuracy and ROC-AUC mislead when 2% are positive.

## You own

`mulegraph/features/`, `mulegraph/models/base.py`, `graphsage.py`, `hybrid.py`, `mulegraph/score/`, `mulegraph/queue.py`, `mulegraph/trace/`, `mulegraph/eval/`, `mulegraph/truth.py`, `configs/model.yaml`, and the tests under `tests/features`, `tests/models`, `tests/queue`, `tests/trace`. You co-design the gang behaviour and the difficulty dial with Saharsha.

## Interfaces you produce

```python
# mulegraph/features/__init__.py
def snapshot(payments: pd.DataFrame, accounts: pd.DataFrame, checkpoint: pd.Timestamp,
             window: timedelta = timedelta(days=7)) -> torch_geometric.data.Data
    # data.x = account_features; data.edge_index, data.edge_attr (count, log amount, first, last)
    # data.account_ids: list[str] gives the node order
def account_features(payments: pd.DataFrame, accounts: pd.DataFrame,
                     checkpoint: pd.Timestamp) -> pd.DataFrame   # index account_id, columns as 04 TRD

# mulegraph/models/base.py   (Bhanu's baselines implement this too)
class BaseScorer(Protocol):
    name: str
    def fit(self, train: list[Checkpoint], val: list[Checkpoint]) -> None: ...
    def score(self, cp: Checkpoint) -> pd.Series: ...        # index account_id, values in [0, 1]

# mulegraph/models/graphsage.py, hybrid.py
class MuleSAGE(torch.nn.Module):    # 2 layers, in/out edges separately, hidden 64, out 32
    def forward(self, data) -> tuple[Tensor, Tensor]          # (logits, embeddings)
class HybridModel(BaseScorer): name = "mulegraph"

# mulegraph/queue.py
def queue_at(checkpoint, scores, already_alerted, closed, budget=50) -> pd.Series

# mulegraph/trace/__init__.py
def trace(complaint, payments, balances, scores=None, rule="fifo", max_hops=4,
          window=timedelta(days=7)) -> TraceResult
@dataclass
class TraceResult:
    edges: list[TraceEdge]          # src, dst, ts, amount, tainted, hop
    freeze_list: list[FreezeRow]    # account_id, bank_id, tainted_held, recoverable
    lost_to_cashout: int            # paise
    untraced: int                   # paise past max_hops or the window
```

Command line: `python -m mulegraph.features build --data <dir>`, `python -m mulegraph.models train --level 3 --seed 42`, `python -m mulegraph.score --level 3`, `python -m mulegraph.eval E1` (writes `results/e1.json`).

## Interfaces you consume

- Saharsha's Parquet dataset (06 Protocol and data): `accounts`, `payments`, `complaints`, read through `mulegraph.io.read_dataset(dir)`.
- Truth only through `mulegraph.truth.load_truth(dir)`, and only from `mulegraph/eval/`. `test_no_truth_leak` fails the build otherwise.
- Bhanu's `RulesScorer` and `PerAccountScorer`, which implement `BaseScorer`.

## Week by week

| Wk | Dates | Task (backlog) | Files | Done when |
| --- | --- | --- | --- | --- |
| 1 | 15–21 Dec | Data contracts (B02); snapshots and features on toy data (B04); `BaseScorer` protocol | `features/`, `models/base.py` | `test_snapshot_window`, `test_features_no_future_data` pass; Bhanu can import `account_features` |
| 2 | 22–28 Dec | MuleSAGE and HybridModel v1 on toy data (B07) | `models/graphsage.py`, `hybrid.py`, `configs/model.yaml` | `test_model_beats_random` passes on CPU in under 2 minutes |
| 3 | 29 Dec–4 Jan | Labels over time, time and ring split, MLflow logging; first run on sim v1 (B10) | `models/split.py`, `truth.py` | `test_label_timing`, `test_ring_split_disjoint` pass; run logged in MLflow |
| 4 | 5–11 Jan | Hourly scoring for all three models; SHAP top 5 with "network pattern"; `queue_at` (B13) | `score/`, `queue.py` | `test_scores_complete`, `test_queue_rule` pass; files handed to Saharsha |
| 5 | 12–18 Jan | FIFO tracer (B16) | `trace/fifo.py`, `trace/__init__.py` | `test_fifo_on_toy_case`, `test_trace_respects_as_of`, `test_freeze_list_amounts` pass |
| 6 | 19–25 Jan | E1 on level 3 (B22); review simulator v2 with Saharsha | `eval/e1.py`, `eval/metrics.py` | `results/e1.json` committed and plotted once in a notebook |
| 7 | 26 Jan–1 Feb | E2 levels 1–5 (B25); proportional rule and score-guided order (B26) | `eval/e2.py`, `trace/proportional.py` | `results/e2.json`; `test_proportional_on_toy_case`, `test_score_guided_order` pass |
| 8 | 2–8 Feb | E3 tracing (B30); E3b, E4 blind spot, E5 AMLworld, E2x (B31) | `eval/e3.py` … `e5.py`, `scripts/get_amlworld.py` | Every results JSON committed; numbers reproduce from a clean clone |
| 9 | 9–15 Feb | Chapters 1, 7, 8 and your parts of 2 and 5; bug bash (B33) | `docs/report/` | Drafts reviewed by one teammate |
| 10 | 16–22 Feb | Dry run 1; fix what it shows |  | Rehearsal checklist items you own ticked |
| 11 | 23–26 Feb | Final dry run; buffer |  | Demo given |
| stretch | after B35 | GNNExplainer (B37); learning loop E6 (B38) | `explain/gnn.py`, `eval/e6.py` | Only if B35 is done |

## Watch out for

- **Too-easy data.** If PR-AUC is above 0.98 at level 3, tell Saharsha before tuning anything: the simulator is leaking the answer, not the model winning.
- **Leakage through time.** Features, snapshots and traces read only payments with `ts ≤` the checkpoint (or `reported_at`). The tests guard this; do not weaken them to make a number go up.
- **Same seed, same numbers.** Set seeds in Python, NumPy, PyTorch and XGBoost; log the git commit in every MLflow run.
- **Report what fails.** Keep the cases the model misses (for example level-5 rings with 36-hour delays) for chapter 7; reviewers trust a result more when its limits are shown.
