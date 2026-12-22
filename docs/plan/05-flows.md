# 05 Flows

> Copied from the planning document on 22 December 2026. For current tasks and status, use the GitHub issues. Known corrections are in [README.md](README.md).

Each flow below is what the user does and what the system does, step by step. API paths and message shapes are in 06 Protocol and data.

## Log in

1. The user enters a username and password on `/login`.
2. `POST /auth/login` checks the bcrypt hash and returns a JWT (8-hour expiry) with the role `investigator` or `admin`.
3. The web app keeps the token in memory and sends it as `Authorization: Bearer …` on every call; a 401 sends the user back to login.

## Triage the alert queue

1. The investigator opens Alerts; the app calls `GET /alerts?level=3&day=34&model=mulegraph`.
2. The API returns the day's final queue (or, during replay, the running queue at the replay clock): rank, account, bank, score, status, top reason.
3. The investigator clicks a row; the app calls `GET /accounts/{id}` and `GET /accounts/{id}/graph?hops=2` and shows the profile, recent payments, the payment graph and the "why flagged" list.
4. The investigator presses Freeze, False alarm or Add note; the app calls `POST /cases/{account_id}/action`.
5. The API updates the case, writes one `audit_log` row (user, action, time, note), and returns the new case; the queue row's status changes.

## Case status

*Diagram: A case moves from NEW to FROZEN or FALSE, and every move is audited (Case status · 3 states, admin can reopen)*

enters queue\
Freeze\
False alarm\
admin\
reopens\
NEW\
FROZEN\
FALSE

Notes can be added in any state. Only an admin can reopen a FROZEN or FALSE case, and the reopen is audited like any other action. Accounts in a FROZEN or FALSE case are skipped by the next day's queue.

## Trace a complaint

1. The investigator opens Complaints and picks one reported before the current clock (or any, outside replay).
2. The app calls `POST /trace` with the complaint ID and the rule (`fifo` or `proportional`).
3. The API loads payments and balances up to `reported_at`, plus scores, and calls the trace engine.
4. The engine returns the tree, the freeze list and the amount lost to cash-out; the API returns them as JSON.
5. The app draws the Sankey and the freeze list. "Freeze all" calls `POST /cases/{account_id}/action` for each account on the list; "Export" calls `GET /trace/{trace_id}/export?format=pdf`.

## Replay a day

1. The admin or investigator opens Replay, picks a test day and a speed (1 simulated hour per 2, 5 or 10 seconds), and presses Start.
2. The app opens `WS /ws/replay?level=3&day=34&speed=5`.
3. The server streams `payment` messages in time order (sampled to at most 30 per second for display) and, at each simulated hour, a `queue` message with the running top 50.
4. The app shows a ticker of payments, highlights payments that touch queued accounts, and fills the queue panel.
5. Pause sends `{"type": "pause"}`; Resume sends `{"type": "resume"}`. At the end of the day the server sends `end`; the Reveal button then calls `GET /replay/{day}/reveal` (admin only), which marks which queued accounts were real mules.

## Prepare a demo (admin)

1. Run the offline pipeline for levels 1–5 on a GPU laptop (03 Architecture, pipeline order).
2. Copy `data/` and `results/` to the demo laptop; run `make load LEVEL=1` … `LEVEL=5`.
3. `docker compose up`; log in as admin; pick the level in Settings (`POST /admin/level`).
4. Press "Reset cases" (`POST /admin/reset`), which clears cases and audit rows for a clean start.
