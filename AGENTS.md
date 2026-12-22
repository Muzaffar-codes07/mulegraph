# Working on MuleGraph

Read this first if you are an AI tool helping one of us, or a person new to the repo.

MuleGraph finds money-mule accounts in a simulated UPI-style payment network, and traces stolen money through them. Three people build it. Each task is one GitHub issue, and the issues say who waits for whom.

- **What to do next:** [issue #7](https://github.com/Muzaffar-codes07/mulegraph/issues/7), and the [project board](https://github.com/users/Muzaffar-codes07/projects/3)
- **How things should work:** [docs/plan/](docs/plan/README.md)
- **Why we decided things:** [docs/decisions/](docs/decisions/)

## Start of every session

1. Find out who you are helping: `gh api user --jq .login`

   | Login | Person | Owns |
   |---|---|---|
   | `Muzaffar-codes07` | Muzaffar | `mulegraph/features/`, `models/`, `score/`, `trace/`, `eval/`, `queue.py`, `configs/model.yaml` |
   | `Saharshavibes` | Saharsha | `mulegraph/sim/`, `configs/sim/`, `api/`, `web/src/pages/Replay.tsx`, Docker, Makefile |
   | `vbtgongithub` | Bhanu | `web/` except the replay page, `mulegraph/models/rules.py`, `per_account.py`, `mulegraph/explain/` |

2. List their tasks that nothing is blocking, in order:

   ```
   gh issue list --assignee @me --search "-is:blocked sort:created-asc" --limit 100
   ```

3. Take the first one, unless your user names another. Read all of it: `gh issue view <number> --comments`
4. Tell your user which issue you are starting, then comment on it so the others know.

## One issue, one pull request

- Do only what the issue says. Don't start the next issue in the same PR, even if it looks quick.
- Change only the files the issue lists. If you need a file someone else owns, comment on the issue and ask first.
- Branch from `main`, using the branch name in the issue (`<name>/<topic>`).
- Write `Closes #<number>` in the PR description. Merging then closes the issue and unblocks whoever waits for it.
- A PR needs one approval from another member and green CI. Then merge with squash.
- Ideas and bugs you find on the way become new issues, not extra commits.

## When the issue is blocked

Check "Blocked by" in the issue. If one of those is still open:

1. Tell your user who it is waiting for, and what lifts it. The issue says both.
2. Offer to write a short comment that asks that person.
3. Do only what "While you wait" says. If there is no such line, take the next unblocked issue.

Don't write a stand-in for a module someone else owns. It hides mismatches until the real one arrives.

## Rules that must hold

- **Money is integer paise.** Never floats.
- **Time** is simulated IST with no timezone. Days are 1–45: train 1–24, validation 25–30, test 31–45. Day 1 is 2026-06-01, and a 00:00 checkpoint belongs to the day that just ended.
- **Data contracts are frozen.** Changing `mulegraph/io.py` or `mulegraph/truth.py` needs approval from all three of us.
- **Ground truth stays out of the models.** Only `mulegraph/eval/` and `api/app/routers/results.py` may read it. The simulator may write it.
- **One alert queue rule:** `mulegraph/queue.py`. Call it, never copy it.
- **Nothing after the checkpoint.** Features and traces read only payments up to that time.
- **Don't weaken a test to make it pass.** If a test is wrong, say why in the PR.
- **Never commit** `data/`, `mlruns/`, `.env`, passwords, or model files over 50 MB.
- **No co-author lines in commits.**

## Before you open a PR

```
ruff check .
ruff format --check .
pytest -m "not slow"
npm --prefix web run typecheck
npm --prefix web run lint
npm --prefix web test
```

Run the Python checks for Python changes and the web checks for web changes. Report what you ran and what failed. Then add a few lines to `docs/report-notes/<name>.md`: what you built, what broke, what you decided and why.
