# Report outline: Muzaffar

Chapters 1, 7 and 8, and Muzaffar's parts of chapters 2 and 5. About 21 of the 40–60 pages.

- Section order and numbers may change when the college template arrives (#45).
- Every number comes from a file in `results/`. Until that file exists, the draft leaves a gap, not a guess.
- Sections marked "if done" depend on an experiment that may be cut. If it is cut, the section goes too, and 7.10 says so.

## Chapter 1: Introduction (4 pages)

| Section | What it says |
| --- | --- |
| 1.1 The problem | Money from a UPI scam passes through several mule accounts and is cashed out, often before the victim reports it. |
| 1.2 Why checking one account at a time is not enough | One mule's payments can look ordinary; the clue we test is the chain of accounts the money moves through. |
| 1.3 What banks have today | RBI's MuleHunter.AI already looks for mule accounts, but it is closed to outsiders, so we can't compare against it. |
| 1.4 Research question | Does looking at how money flows between accounts find mule networks that per-account checks miss, and how much is lost when each bank sees only its own customers? |
| 1.5 Objectives | Build a payment simulator, detect mules from the payment graph, trace a reported scam to a freeze list, give investigators a dashboard, and measure all of it. |
| 1.6 What we built and what we reused | We built the simulator, features, tracing, experiments and dashboard; we reused GraphSAGE layers, XGBoost, SHAP, the AMLworld dataset and NPCI's published statistics. |
| 1.7 Scope | All data is simulated or public: no real customers, no bank connection, and the "live" view replays stored payments. |
| 1.8 How the report is organised | One sentence for each chapter that follows. |

## Chapter 2: Literature survey, Muzaffar's part (3 of 8 pages)

Saharsha covers UPI fraud, NPCI and RBI. Bhanu covers explainability and existing tools.

| Section | What it says | Start from |
| --- | --- | --- |
| Graph neural networks | How a network learns about an account from its neighbours, and why GraphSAGE can score accounts it never saw in training. | Hamilton, Ying and Leskovec, 2017, [arXiv:1706.02216](https://arxiv.org/abs/1706.02216) |
| Graphs for finding laundered money | On Bitcoin data a random forest beat a graph network, and the authors suggested combining the two, which is the approach we take. | Weber et al., 2019, [arXiv:1908.02591](https://arxiv.org/abs/1908.02591) |
| The AMLworld dataset | What this public simulated dataset contains, and how it differs from ours: it labels payments, not accounts, and isn't about UPI. | Altman et al., 2023, [arXiv:2306.16424](https://arxiv.org/abs/2306.16424) |
| Following stolen money | The known rules for mixed money: first in, first out, and equal shares (called "haircut" in Bitcoin tracing). | Anderson, Shumailov and Ahmed, 2018, [Making Bitcoin Legal](https://www.cl.cam.ac.uk/~rja14/Papers/making-bitcoin-legal.pdf) |
| The gap | What these leave open for UPI-style payments, and which part of it we take on. | Written last, with Saharsha and Bhanu |

## Chapter 5: Implementation, Muzaffar's part (4 of 12 pages)

Saharsha covers the simulator, API and replay. Bhanu covers the web app and the two baselines.

| Section | What it says |
| --- | --- |
| Account features | What we compute for each account every hour, such as how fast money leaves after it arrives, using only payments made up to that hour. |
| Payment graph | Accounts are points and the last 7 days of payments are the arrows between them. |
| The model | GraphSAGE turns each account's surroundings into 32 numbers, and XGBoost combines them with the account features into one score. |
| Labels, and keeping the test fair | When an account starts to count as a mule, why test days come after training days, and why no test ring is seen in training. |
| Scoring and the alert queue | Every hour is scored, and each day's queue holds the 50 highest-scoring accounts not already alerted or closed. |
| Reasons for an alert | How SHAP gives the five factors that moved a score most, before Bhanu's templates turn them into sentences. |
| Tracing | How a complaint is followed up to 4 hops and 7 days using only payments made before it was reported, with one small worked example. |
| Choices in the tracing | Why an account's own money is taken to leave before stolen money, and what that costs in accuracy. |
| What went wrong first | Our first graph model scored worse than random until its inputs were scaled properly, and how we found that. |

## Chapter 7: Results (8 pages)

| Section | What it says | Numbers from |
| --- | --- | --- |
| 7.1 How we measured | The test days (31–45), the limit of 50 alerts a day, and the four measures, each explained in one plain sentence. | none |
| 7.2 The test data | How many accounts, payments, mules, rings and innocent look-alikes the test period has. | no file yet, see below |
| 7.3 Does the graph help? (E1) | Rules, per-account XGBoost and MuleGraph compared on level 3, whichever wins. | `e1.json` |
| 7.4 When gangs hide better (E2) | How each method changes from level 1 to level 5, including any level where simple rules are enough. | `e2.json` |
| 7.5 When gangs change after training (E2x, if done) | What happens to a model trained on level 3 when it meets level 5. | `e2x.json` |
| 7.6 What one bank can't see (E4, if done) | Mules caught with every bank's payments against each bank alone, and how many rings no single bank fully sees. | `e4.json` |
| 7.7 How accurate is the tracing? (E3) | How much stolen money the trace places in the right account, checked against the simulator's own record. | `e3.json` |
| 7.8 What reporting late costs (E3b, if done) | How much can still be recovered when the victim reports after 1, 6, 24 and 72 hours. | `e3b.json` |
| 7.9 Data we didn't make (E5, if done) | The same three methods on AMLworld. | `e5.json` |
| 7.10 What MuleGraph misses | Which mules were missed and which innocent accounts were flagged, with two or three followed in detail, and any experiment we cut. | no file yet, see below |
| 7.11 The system in use | Screenshots of one case from alert to reasons to trace to freeze list. | screenshots |
| 7.12 Answer and limits | A direct answer to both halves of the research question, then the limits listed below. | the files above |

Limits that 7.12 must state:

- We made the main dataset ourselves, so the results show what works in our simulator, not in a real bank.
- The test period has few rings, so one ring can move a result. We repeat with several seeds if time allows.
- Flagging a mule before its first scam money arrives earns no credit and no penalty (#38).
- Mules from training rings can still take places in the queue on test days (#63).
- The simulator's mules forward stolen money first, but the trace assumes their own money leaves first, so some disagreement in E3 is expected (#55).
- We couldn't compare against MuleHunter.AI.

Two sections need numbers that no results file is planned to hold:

- **7.2** needs the dataset counts.
- **7.10** needs the missed mules and false alarms, with each mule's role and ring.

Both are easiest to save while E1 runs (#63).

## Chapter 8: Conclusion and future scope (2 pages)

| Section | What it says |
| --- | --- |
| 8.1 What we found | The answer to the research question in one paragraph, with the main number for each half. |
| 8.2 What we learned | What we would do differently, taken from our report notes. |
| 8.3 Banks working together | Federated learning could let banks train one model without sharing customer data; 7.6, if done, shows what a single bank misses today. |
| 8.4 Live payments | What would have to change to score payments as they happen instead of every simulated hour. |
| 8.5 Trying it with a bank | What a pilot would need: real labels, privacy approval, and a person who decides every freeze. |
