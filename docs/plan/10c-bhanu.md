# Bhanu: dashboard and baselines

> Copied from the planning document on 22 December 2026. For current tasks and status, use the GitHub issues. Known corrections are in [README.md](README.md).

**Goal.** Build every screen the reviewers will see and the two baselines MuleGraph is measured against. The baselines are your ML piece: they must be strong and fair, because a weak baseline makes the main result meaningless. You also own the plain-English reasons, the test plan and the demo script, so you are the person who checks that the whole product hangs together.

**Machine.** Your GPU laptop is useful but not needed: the baselines are XGBoost on tabular features and train on CPU in minutes.

## Learn first (weeks 1–2)

- React docs ("Quick start", "Thinking in React") and the TypeScript handbook basics.
- Vite guide; Mantine docs for `AppShell`, `Table`, `Button`, `Modal`, `Notifications`.
- sigma.js and graphology docs: load a graph, colour and size nodes, handle clicks.
- Recharts examples: `LineChart`, `BarChart`, `Sankey`.
- XGBoost Python intro and SHAP's "An introduction to explainable AI with Shapley values" notebook.
- Vitest with React Testing Library; Playwright "Getting started".

## You own

`web/` except the replay page, `mulegraph/models/rules.py`, `mulegraph/models/per_account.py`, `mulegraph/explain/templates.py`, `api/app/templates/freeze_request.html`, `web/e2e/`, `docs/demo-script.md`, the 09 Test plan tab, and UI consistency across all pages.

## Interfaces you produce

```python
# mulegraph/models/rules.py, per_account.py   (implement Muzaffar's BaseScorer)
class RulesScorer(BaseScorer): name = "rules"            # R1-R4 as 04 TRD
class PerAccountScorer(BaseScorer): name = "per_account" # XGBoost on features only

# mulegraph/explain/templates.py
NETWORK_PATTERN = "Connected to accounts that behave like mules"
def render(factors: list[dict], features: pd.Series) -> list[str]
    # factors: [{feature, value, contribution}], top 5; returns one sentence each
```

```ts
// web/src/api/schema.ts is generated, never edited:
//   npx openapi-typescript http://localhost:8000/openapi.json -o src/api/schema.ts
export function api<T>(path: string, init?: RequestInit): Promise<T>   // adds the JWT header
export const rupees = (paise: number) => new Intl.NumberFormat('en-IN',
  { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(paise / 100)

<AlertTable rows={Alert[]} onOpen={(accountId: string) => void} />
<PaymentGraph nodes={GraphNode[]} edges={GraphEdge[]} focusId={string} onSelect={(id: string) => void} />
<ReasonList reasons={string[]} />
<CaseActions accountId={string} status={'NEW' | 'FROZEN' | 'FALSE'} onDone={() => void} />
<TraceSankey result={TraceResponse} />
<FreezeList rows={FreezeRow[]} onFreezeAll={() => void} />
<ResultsCharts results={ResultsResponse} />
```

Routes: `/login`, `/alerts`, `/accounts/:id`, `/complaints`, `/trace/:complaintId`, `/replay` (Saharsha), `/results`, `/settings` (admin only).

## Interfaces you consume

- `account_features()` and `BaseScorer` (Muzaffar, week 1); the REST API and `/openapi.json` (Saharsha, from week 4); `results/*.json` (Muzaffar, from week 6).
- Until week 4, your own fixtures in `web/src/api/fixtures/`. Hand them to Saharsha in week 2 so the API returns the same shapes.

## Week by week

| Wk | Dates | Task (backlog) | Files | Done when |
| --- | --- | --- | --- | --- |
| 1 | 15–21 Dec | Data contracts (B02); web shell, login page, queue on mock JSON (B05) | `web/src/pages/Login.tsx`, `Alerts.tsx`, `api/fixtures/` | Queue shows 50 mock rows; `AlertQueue.test.tsx` passes |
| 2 | 22–28 Dec | Account view with mock graph and reasons (B08); fixtures to Saharsha | `pages/Account.tsx`, `components/PaymentGraph.tsx`, `ReasonList.tsx` | A 100-node mock graph pans and zooms smoothly |
| 3 | 29 Dec–4 Jan | Rules and per-account baselines (B11) | `models/rules.py`, `per_account.py` | `test_rules_on_toy`, `test_per_account_model` pass; runs in MLflow |
| 4 | 5–11 Jan | Web app on the real API with generated types (B14) | `api/schema.ts`, `api/client.ts` | Alerts and Account show real data: the end-to-end skeleton |
| 5 | 12–18 Jan | Reason templates and case-action UI (B17); chapter outline (B18) | `explain/templates.py`, `components/CaseActions.tsx` | Reasons read as sentences; `ReasonList.test.tsx`, `CaseActions.test.tsx` pass |
| 6 | 19–25 Jan | Trace view: Sankey, freeze list, Freeze all (B23) | `pages/Trace.tsx`, `components/TraceSankey.tsx`, `FreezeList.tsx` | `TraceView.test.tsx` passes |
| 7 | 26 Jan–1 Feb | Results page for E1 and E2 (B27); freeze-request export (B28) | `pages/Results.tsx`, `templates/freeze_request.html` | Charts render from `GET /results`; PDF and CSV open |
| 8 | 2–8 Feb | Results page complete; UI polish pass (B32) | `pages/Results.tsx`, all pages | Every chart drawn from stored results; one style across pages |
| 9 | 9–15 Feb | Chapter 6, your parts of 2, 4 and 5, references; Playwright demo spec; bug bash (B33) | `docs/report/`, `web/e2e/demo.spec.ts` | `demo.spec.ts` passes against `make demo` |
| 10 | 16–22 Feb | Backup demo video; dry run 1 | `docs/demo-script.md` | Video on laptop and USB |
| 11 | 23–26 Feb | Final dry run; buffer |  | Demo given |

## Watch out for

- **Fair baselines.** Tune the rules thresholds and the per-account XGBoost on the validation days, exactly as hard as Muzaffar tunes his model, and log both in MLflow. Chapter 7 must be able to say so.
- **Big graphs.** Cap the 2-hop graph at 200 nodes (largest amounts first) and say "showing 200 of N"; sigma slows down past that on a laptop.
- **No truth on investigator screens.** Only the Results page and the replay reveal show ground truth. Never import it anywhere else in `web/`.
- **Money format.** Format every amount with the one `rupees()` helper, so ₹1,12,000 appears the Indian way everywhere.
