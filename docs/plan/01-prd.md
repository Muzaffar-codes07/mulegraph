# 01 PRD

> Copied from the planning document on 22 December 2026. For current tasks and status, use the GitHub issues. Known corrections are in [README.md](README.md).

MuleGraph helps a fraud investigator find money-mule networks early and recover stolen money. It looks at how money flows between accounts, not at one payment at a time. Success means catching more mules within 24 hours of their first scam money than rule checks or a per-account model, with the same 50 alerts a day.

## Problem

Payment scams in India (digital arrest, fake investments, fake jobs) move stolen money through mule accounts: accounts rented, sold or borrowed, which receive the money and pass it on in layers until it is withdrawn as cash. Banks mostly use rule checks that look at one payment or one account at a time. The real warning sign is the chain: many new senders, money out within minutes, the same receivers flagged elsewhere. RBI's MuleHunter.AI applies AI to this but is closed to outsiders, and no public tool lets a student or researcher test graph methods on realistic UPI-style data.

## Users

| User | What they need | What they do in MuleGraph |
| --- | --- | --- |
| Investigator (bank fraud cell or cyber-crime cell) | A short, ranked list of suspicious accounts each day, with reasons they can check | Works the alert queue, opens accounts, freezes or dismisses, traces complaints |
| Admin | A clean demo state and the right dataset loaded | Switches difficulty level, resets cases, sees results |
| Evaluator (guide, review panel) | Evidence that the method works and the team built it | Watches the demo, reads the Results page and the report |

## Goals

1. Find mule accounts from the payment graph, and beat rules and a per-account model on the same alert budget.
2. Trace a reported scam forward and produce a freeze list with recoverable amounts.
3. Give the investigator a workbench: queue, account view with reasons, case actions, trace view, replay.
4. Show two experiments beyond the model: the difficulty dial and the blind spot.
5. Produce honest, reproducible results, and the report and slides that go with them.

## Non-goals and anti-goals

- Not a real banking product: no real UPI, NPCI or bank data or integration.
- No streaming infrastructure (Kafka); replay fakes "live".
- No federated learning; it is future scope that the blind-spot result motivates.
- Failure even if it works: results that look too perfect; a demo that needs the internet or a live training run; anything that looks copied; ground truth leaking into the model or the investigator's screens.

## User stories

| ID | As a… | I want to… | So that… |
| --- | --- | --- | --- |
| US-01 | Investigator | see today's top 50 risky accounts | I spend my day on the likeliest mules |
| US-02 | Investigator | read why an account was flagged, in plain English | I can check the reason before acting |
| US-03 | Investigator | see the account's 2-hop payment graph | I can see the ring around it |
| US-04 | Investigator | freeze an account or mark it a false alarm, with a note | the decision is recorded and the queue moves on |
| US-05 | Investigator | trace a victim's complaint to where the money is now | I know which accounts to freeze and how much I can recover |
| US-06 | Investigator | export a freeze request | I can send it to the banks involved |
| US-07 | Admin | replay a test day at a chosen speed | the panel sees detection happen as if live |
| US-08 | Admin | switch difficulty level and reset cases | each demo starts clean |
| US-09 | Evaluator | compare MuleGraph with the baselines on one page | I can judge the claim from the numbers |
| US-10 | Evaluator | see where MuleGraph fails | I trust the results |

## Success metrics

| Metric | Target | Why this target |
| --- | --- | --- |
| Caught within 24 hours, level 3 | Higher than both baselines | The core claim of the project |
| PR-AUC, level 3 | Higher than both baselines | Budget-free check of the same claim |
| Results across levels 1–5 | MuleGraph degrades more slowly than the baselines | Shows robustness, not one lucky setting |
| Tracing accuracy (FIFO) | Reported vs the taint ledger, whatever it is | Honest measurement, no target to game |
| Demo | All 8 script steps work offline in under 10 minutes | Final review requirement |

## Release scope

P0 is everything the demo script needs: simulator with difficulty dial, model, both baselines, SHAP reasons, alert queue, account view, case actions, login, FIFO tracing with Sankey and freeze list, replay, and experiments E1 to E3. P1 adds proportional tracing, score-guided tracing, freeze-request export, golden hour, blind spot, AMLworld, and NPCI calibration. P2 (stretch) is GNNExplainer, the learning loop and Kafka streaming.
