# Report outline: Bhanu
Chapter 6 and the references and appendices, Bhanu's diagrams in chapter 4, and Bhanu's parts of chapters 2 and 5.
- Section order and numbers may change when the college template arrives (#45).
- Every number comes from a file in `results/` or from CI. Until it exists, the draft leaves a gap, not a guess.
- Diagram numbers (D4, D5, ...) refer to `docs/11-engineering-diagrams.md`. Saharsha draws the architecture, DFD, ER and deployment diagrams in chapter 4.

## Chapter 2: Literature survey, Bhanu's part
Muzaffar covers GNNs and AMLworld. Saharsha covers UPI fraud, NPCI and RBI.
| Section | What it says |
| --- | --- |
| Explaining a model's score | How SHAP gives each input a share of a score, and why that suits a tree model such as XGBoost. |
| From factors to sentences | Why an investigator needs "Received money from 9 new senders" and not `new_senders_24h = 9`, and what the research says about explanations people act on. |
| Rule-based mule detection today | What banks use now: fixed thresholds on speed, volume and new counterparties. This is the rules baseline. |
| Machine learning on one account at a time | Gradient-boosted trees on per-account features, the usual approach that MuleGraph's graph is compared against. |
| Existing tools | What MuleHunter.AI and similar systems are known to do, from public sources only, and why we can't compare against them. |

## Chapter 4: System design, Bhanu's diagrams
Saharsha covers architecture, DFD, ER and deployment. Each section has the diagram and a short reading of it.
| Section | What it says |
| --- | --- |
| 4.x Use case diagram (D4) | The investigator and the admin, and what each can do: view alerts, open an account, freeze or mark a false alarm, trace a complaint, view results, switch level. |
| 4.x Class diagram (D5) | The main classes, such as the model interface, the three scorers, the queue and the trace engine, and how they relate. |
| 4.x Sequence: triage and freeze (D7) | An investigator opens an alert, reads the reasons and freezes the account, with the audit entry written. |
| 4.x Sequence: trace a complaint (D8) | A complaint goes to the trace engine and comes back as a Sankey and a freeze list. |
| 4.x Activity: money tracing (D12) | The steps of the trace, from the complaint to the freeze list, including the hop and time limits. |
| 4.x State diagram | The life of a case: NEW, FROZEN, FALSE and reopened. Taken from `docs/05-flows.md`. |
| 4.x User flow (D14) | How an investigator moves between screens, from login to results. |

## Chapter 5: Implementation, Bhanu's part
Muzaffar covers features, model, queue and tracing. Saharsha covers the simulator, API and replay.
| Section | What it says |
| --- | --- |
| The web app | React, TypeScript and Mantine, with fixture data first and the real API after, and one place that formats rupees from paise. |
| Alerts and account pages | The alert queue, the account page with its payment graph, and why reasons that speak against an alert are shown apart. |
| The payment graph view | How the graph around an account is drawn, how large neighbourhoods are cut down, and why it works without a network. |
| Trace and freeze screens | The Sankey, the freeze list, how money that flows back to an earlier account is shown, and the FIFO and proportional switch. |
| Case actions | Freeze, False alarm and Note, and the history list that shows who did what. |
| The rules baseline | The simple checks (R1 to R4) a bank would use, and how their thresholds were set on validation days. |
| The per-account XGBoost baseline | The same learner as MuleGraph without the graph, tuned as hard as MuleGraph. |
| Plain-sentence reasons | How the top five factors become sentences, and how percentages above 100 and negative factors are handled. |
| What went wrong first | One or two bugs found while building the screens or baselines, taken from `docs/report-notes/bhanu.md`. |

## Chapter 6: Testing (about 6 pages)
| Section | What it says | Numbers from |
| --- | --- | --- |
| 6.1 What must never be wrong | Money adds up, models never see the answer key, and the demo runs with the network off. Every test is built around these. | none |
| 6.2 Test levels | Unit, property, leakage, model sanity, API, frontend, end to end, performance and demo rehearsal, with the tool and when each runs. | `docs/09-test-plan.md` |
| 6.3 Simulator and data tests | Schema, non-negative balances, conserved stolen money, mule counts and complaint timing, for any seed and level. | CI |
| 6.4 Leakage and fairness tests | No module outside the allowed ones reads ground truth, features use no future data, and no ring is in both train and test. | CI |
| 6.5 Model and tracing tests | Beats random on toy data, scores are complete, hand-worked FIFO and proportional cases match, and a trace uses only payments before the report. | CI |
| 6.6 API tests | Every endpoint, roles (403 and 401), and one audit row for each case action. | CI |
| 6.7 Frontend tests | Vitest and Testing Library on fixture JSON: queue rows, reason list, account page, Sankey and freeze list. | CI |
| 6.8 End-to-end test | The Playwright run of the demo path with no console errors. | `web/e2e/` |
| 6.9 Coverage and speed | Line coverage against the 70% and 60% targets, and timings against the limits for queue, graph, trace and replay. | coverage report, `scripts/perf_check.py` |
| 6.10 Bugs found and how they were handled | A few real bugs from the bug bash, each with its test that failed before the fix. | GitHub issues |
| 6.11 Demo rehearsal | The offline checklist and the results of the two dry runs. | dry-run notes |

## References and appendices
| Section | What it says |
| --- | --- |
| References | Every citation from all chapters in one style, collected from each person's notes. |
| Appendix A: data formats | The file formats, database tables and API shapes, from `docs/06-protocol-and-data.md`. |
| Appendix B: test list | The full list of tests and the requirement each one checks. |
| Appendix C: screens | Screenshots of each page with a line on what it is for. |
