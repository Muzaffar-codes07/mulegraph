# The plan

What MuleGraph should do and how. These pages were copied from our planning documents on 22 December 2026, so that everyone and every AI tool can read them here.

Tasks, owners and status are not kept here. They are in the [issues](https://github.com/Muzaffar-codes07/mulegraph/issues/7) and on the [project board](https://github.com/users/Muzaffar-codes07/projects/3).

| Page | Read it for |
|---|---|
| [00-project-plan.md](00-project-plan.md) | The whole project on one page: features, risks, measures, demo script |
| [00-overview.md](00-overview.md) | Team, key dates, conventions |
| [01-prd.md](01-prd.md) | Who it is for and how we know it worked |
| [02-srs.md](02-srs.md) | Every requirement and the test that proves it |
| [03-architecture.md](03-architecture.md) | The parts and how they connect |
| [04-trd.md](04-trd.md) | How the simulator, features, models, queue, tracing and experiments work |
| [05-flows.md](05-flows.md) | What happens step by step on each screen |
| [06-protocol-and-data.md](06-protocol-and-data.md) | File, database, API and replay message shapes |
| [07-repo-setup.md](07-repo-setup.md) | Folders, tools, commands |
| [08-schedule-and-backlog.md](08-schedule-and-backlog.md) | The original 39 work items |
| [09-test-plan.md](09-test-plan.md) | What is tested, and the rehearsal checklist |
| [10-owner-build-plans.md](10-owner-build-plans.md) | Handoffs and report chapters. Per person: [Muzaffar](10a-muzaffar.md), [Saharsha](10b-saharsha.md), [Bhanu](10c-bhanu.md) |
| [11-engineering-diagrams.md](11-engineering-diagrams.md) | What each report diagram contains |

## If two sources disagree

1. An issue, or a decision in [docs/decisions/](../decisions/), wins over these pages.
2. `mulegraph/io.py` and `mulegraph/truth.py` win for data shapes.
3. Then `06-protocol-and-data.md` for shapes and `04-trd.md` for algorithms.

## Known corrections

| The plan says | What holds now |
|---|---|
| Queue code uses `scores.ts` and `floor("D")` (04) | The column is `checkpoint_ts`, and midnight closes the previous day. See `mulegraph/queue.py`. |
| Explanation factors are `{feature, value, contribution}` (10c) | The key is `shap` (06). |
| Admin reset clears cases and audit rows (05, 06) | It clears cases only. The audit history stays. |
| The account graph has at most 300 nodes (06) | The API may send 300, and the page draws at most 200 (10c). |
| `split.py` is in `mulegraph/models/` (10a) | The split reads ring IDs, which are ground truth, so it belongs in `mulegraph/eval/`. |
| Node.js 20 (07) | Node 24. |
| `make toy` also builds features and trains (07) | It writes the toy dataset only. |
| Requirement numbers in the test plan (09) | Some differ from the SRS. The SRS (02) numbers are the right ones. |
