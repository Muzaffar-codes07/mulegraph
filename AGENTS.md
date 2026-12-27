# Working on MuleGraph

Read this first if you are an AI tool helping one of us, or a person new to the repo.

Three people build MuleGraph. Every task is one GitHub issue.

- **What to do, in order:** [issue #7](https://github.com/Muzaffar-codes07/mulegraph/issues/7). If it disagrees with this file, #7 wins.
- **Who is doing what:** [project board](https://github.com/users/Muzaffar-codes07/projects/3)
- **How things should work:** #103 (file formats, database, API), #104 (how each part works), #105 (requirements and tests), #106 (architecture, screens, setup)

Read issues with the [GitHub CLI](https://cli.github.com/), for example `gh issue view 103`. Sign in once with `gh auth login`. The repo is public, so anyone can read what you push or post.

## Find your task

1. Check who you are helping: `gh api user --jq .login`
2. List their open issues that nothing is blocking:

   ```
   gh issue list --assignee @me --search "-is:blocked" --limit 100
   ```

3. Read #7 with `gh issue view 7`. Take the first task in its tables that is also in your list, unless your user names another.
4. Read the whole issue, with its comments: `gh issue view <number> --comments`

## One issue, one pull request

- Work only on an issue assigned to the person you are helping, and do only what it says. Don't start the next one in the same pull request.
- Change only the files the issue lists. If you need another file, say so in a comment on the issue first.
- Branch from `main`, with the branch name given in the issue. Never branch from someone else's branch.
- Write `Closes #<number>` in the pull request description. Merging then closes the issue and unblocks whoever waits for it.
- If it grows past about 500 changed lines, not counting lock files and mock data, stop and split the issue.
- The reviewer named in the issue approves, CI is green, then the owner merges with squash. Have at most one pull request waiting with each reviewer.
- The closed pull requests #1–#6, #101 and #102 are a first attempt. Don't merge them or build on them.

## If the issue is blocked

1. Tell your user who it is waiting for, and what lifts it. The issue says both.
2. Do only what "While you wait" says. If the issue has no such line, stop.

Don't write a stand-in for a part someone else owns.

## Who owns what

| Login | Person | Owns |
|---|---|---|
| `Muzaffar-codes07` | Muzaffar | In `mulegraph/`: `features/`, `models/` (except the baselines), `score/`, `trace/`, `eval/`, `queue.py`, `days.py` |
| `Saharshavibes` | Saharsha | `mulegraph/sim/`, `configs/sim/`, `api/`, the replay page in `web/`, Docker, `Makefile` |
| `vbtgongithub` | Bhanu | `web/` except the replay page, `mulegraph/models/rules.py`, `mulegraph/models/per_account.py`, `mulegraph/explain/` |
| All three | | `mulegraph/io.py`, `mulegraph/truth.py` |

If an issue assigned to you lists a file that someone else owns, the issue wins.

## Rules that always hold

- **Money is integer paise.** Never floats.
- **Days are 1–45:** train 1–24, validation 25–30, test 31–45. Day 1 is 1 June 2026. Times are simulated IST, with no timezone attached.
- **The data formats are frozen.** Changing `mulegraph/io.py` or `mulegraph/truth.py` needs approval from all three of us.
- **Ground truth stays out of the models.** Only `mulegraph/eval/` and `api/app/routers/results.py` may read it. The simulator may write it.
- **Never weaken a test to make it pass.** If a test is wrong, say why in the pull request.
- **Never commit** `data/`, `mlruns/`, `.env`, passwords, or model files over 50 MB.
- **No co-author lines in commits.**
- **Decisions** are comments on the issue that start with `Decision:`. Only a person decides. Never post one unless your user tells you to.

## Before you open a pull request

Run the checks for what you changed, and say in the description what you ran and what failed.

```
ruff check .
ruff format --check .
pytest -m "not slow"

npm --prefix web run typecheck
npm --prefix web run lint
npm --prefix web test
```
