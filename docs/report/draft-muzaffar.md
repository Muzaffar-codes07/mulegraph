# Report draft: Muzaffar

Draft for #88, following [outline-muzaffar.md](outline-muzaffar.md). Only chapter 1 is here so far. Chapters 7 and 8 wait for the final results. `[CHECK]` marks a figure that we have only from a news report and still have to confirm in the official document.

## Chapter 1: Introduction

### 1.1 The problem

UPI lets anyone in India send money from one bank account to another in a few seconds. That speed is useful to the people who pay, and also to the people who steal. In the financial year 2025–26, 17.25 lakh UPI fraud cases were reported, involving ₹1,300 crore. In the first eight months of 2026–27, the number was already higher: 19.45 lakh cases and ₹1,701 crore [1] `[CHECK]`.

A scammer can't keep the stolen money in an account in their own name, because the police could follow it there. They use *money mules* instead. A mule is someone whose bank account receives stolen money and passes it on. Some mules rent out or sell their account. Others don't know what their account is used for.

The money usually moves in steps. The victim pays a first mule. That mule splits the money and sends it to others, and the last ones withdraw it as cash. Once it is cash, nobody can follow it through bank records. So there are two questions to answer quickly: which accounts belong to mules, and where has the money of this victim gone?

This project is about both questions. We call our system MuleGraph.

### 1.2 Why checking one account at a time is not enough

A simple way to look for mules is to check each account by itself. Did it receive a lot of money today? Did it send most of it out again? Is it a new account? The difficulty is that honest people do these things too.

Here is a small example that we made up. A victim loses ₹50,000:

| Time | Payment | What it looks like by itself | An honest reason for the same payment |
| --- | --- | --- | --- |
| 10:00 | Victim to A, ₹50,000 | One large payment comes in | Someone sold a used scooter |
| 10:20 | A to B, ₹25,000 | Half of the money goes out | Rent and deposit for a room |
| 10:25 | A to C, ₹25,000 | The other half goes out | Money sent to a parent |
| 11:10 | B takes out ₹25,000 in cash | One cash withdrawal | Shopping for a wedding |
| 11:30 | C takes out ₹25,000 in cash | One cash withdrawal | Paying workers in cash |

No single row proves anything. Together, they show ₹50,000 passing through three accounts and turning into cash within 90 minutes. The clue is in the chain, and a check on one account sees only its own link.

This doesn't mean that checks on single accounts are useless. An account that passes on everything it receives within minutes stands out without any chain. Whether the chain adds something useful has to be measured, and that is what this project does.

There is a second difficulty. If A, B and C are customers of three different banks, each bank sees only the payments of its own customer. A's bank sees the money leave, but not the cash withdrawals. The banks of B and C see the withdrawals, but not the victim's payment.

### 1.3 What banks have today

Many banks look for mules with fixed rules, such as a limit on how much may pass through an account in a day. According to news reports on the Reserve Bank of India's (RBI) own description, these rules cover only situations that were thought of in advance, raise many false alarms, and leave a lot of slow checking by hand [2] `[CHECK]`.

The Reserve Bank Innovation Hub has therefore built MuleHunter.AI, which uses machine learning to find mule accounts. It gives accounts a confidence score, and the bank decides what to do with them. By 11 December 2026, 31 banks were using it [2, 3] `[CHECK]`.

MuleHunter.AI is the system closest to our work, and it is a real product, while ours is a student project on simulated data. It isn't open to outsiders. We couldn't run it, and we found no published accuracy figures that we could compare with ours. The descriptions we found also don't say clearly whether it follows money from one account to the next. So we make no claim about being better or worse than it. Instead, we compare our method with two simpler ones that we built ourselves: a set of fixed rules, and a machine learning model that looks at one account at a time.

### 1.4 Research question

The project asks one question, with two halves:

> Does looking at how money flows between accounts find mule networks that per-account checks miss, and how much is lost when each bank sees only its own customers?

For the first half, all methods get the same payments and may raise the same number of alerts each day. We then count how many mules each one finds within 24 hours of the first stolen money reaching them. The limit on alerts matters, because people have to check every alert, and a method that flags everybody finds every mule but helps no one.

For the second half, we train and test the same model again for each bank, using only the payments that bank can see.

The answer could be no. If the simpler model does just as well, chapter 7 says so.

### 1.5 Objectives

1. **Build a payment simulator.** It creates UPI-style payments between ordinary people, shops and mule gangs, and records which money was stolen. It has five levels of difficulty, and the gangs hide better at each one.
2. **Find mules from the payment graph.** In this graph, accounts are points and payments are arrows between them. The model gives each account a score every hour, and each alert comes with its reasons in plain sentences.
3. **Trace a reported scam.** Starting from the victim's payment, the system follows the money forward and lists the accounts to freeze, with the amount that could still be recovered from each.
4. **Give investigators a dashboard.** They can see the day's alerts, look at an account and its payments, mark it as frozen or as a false alarm, and trace a complaint.
5. **Measure all of it.** We compare the methods on days and gangs that were not used for training, and report the results whether or not they favour our method.

### 1.6 What we built and what we reused

| Part | Built by us | Reused |
| --- | --- | --- |
| Data | The payment simulator, with its gangs, its innocent look-alikes and its record of the stolen money | NPCI's published statistics, to compare our payments with real ones. IBM's AMLworld dataset [4], as test data that we didn't make |
| Finding mules | The account features, the payment graph, the rules, and the way the two models are combined and trained | GraphSAGE layers [5] from PyTorch Geometric, and the XGBoost library [6] |
| Reasons for an alert | The sentences shown to the investigator | The SHAP method [7], which says how much each feature moved a score |
| Tracing | The trace engine and the freeze list | Two known rules for mixed money: first in, first out, and equal shares |
| Dashboard | The screens, the API and the database design | React, Mantine, FastAPI and PostgreSQL |
| Experiments | The experiments, and the code that runs and checks them | Standard measures from scikit-learn |

GraphSAGE and XGBoost are well known, and combining a graph network with decision trees isn't our idea either. Our own contribution is the simulator, the tracing, and the experiments that answer the question in 1.4.

### 1.7 Scope

- **No real customers.** All payments are simulated or come from a public dataset that is itself simulated. We had no access to real UPI data, which banks can't share.
- **No connection to a bank.** "Freeze" in the dashboard changes a case in our own database and nothing else.
- **Not live.** The system works on stored payments. The replay screen plays back a simulated day to show how alerts would appear during it.
- **Scores once an hour.** An account is scored every simulated hour, not at every payment.
- **A person decides.** The system suggests accounts to check. It never freezes one by itself.

The first point limits what we can conclude. Good results in our simulator show that an idea works on the patterns we put there. They don't show that it would work in a real bank. Section 7.12 comes back to this.

### 1.8 How the report is organised

- **Chapter 2** covers earlier work on UPI fraud, money mules, graph networks and tracing.
- **Chapter 3** describes how things work today and what our system has to do.
- **Chapter 4** shows the design, with diagrams.
- **Chapter 5** explains how we built each part.
- **Chapter 6** describes how we tested the software.
- **Chapter 7** gives the results of the experiments, including the mules we missed.
- **Chapter 8** answers the research question and says what could come next.

### Sources for chapter 1

Bhanu puts these into the report's reference list. Numbers may change there.

1. Ministry of Finance, reply in the Lok Sabha, 21 December 2026. Read in: Inc42, ["UPI Frauds Cross FY26 Tally In Eight Months Of FY27"](https://inc42.com/buzz/upi-frauds-cross-fy26-tally-in-eight-months-of-fy27/), and [Free Press Journal](https://freepressjournal.in/tech/upi-fraud-cases-surge-eightfold-to-1945-lakh-amount-involved-crosses-1700-crore-in-fy27). `[CHECK]` against the reply itself on sansad.in.
2. RBI, *Report on Trend and Progress of Banking in India 2025–26*. Read in: [Let's Data Science](https://letsdatascience.com/news/rbi-deploys-mulehunterai-mule-account-detection-tool-across-ed9abc42), 29 December 2026. `[CHECK]` against the report on rbi.org.in.
3. Digit, ["RBI deploys AI tool across banks to catch fraudsters"](https://www.digit.in/news/general/rbi-deploys-ai-tool-across-banks-to-catch-fraudsters-here-is-everything-you-should-know.html), December 2026.
4. E. Altman et al., "Realistic Synthetic Financial Transactions for Anti-Money Laundering Models", NeurIPS 2023. [arXiv:2306.16424](https://arxiv.org/abs/2306.16424)
5. W. Hamilton, R. Ying and J. Leskovec, "Inductive Representation Learning on Large Graphs", NeurIPS 2017. [arXiv:1706.02216](https://arxiv.org/abs/1706.02216)
6. T. Chen and C. Guestrin, "XGBoost: A Scalable Tree Boosting System", KDD 2016. [arXiv:1603.02754](https://arxiv.org/abs/1603.02754)
7. S. Lundberg and S.-I. Lee, "A Unified Approach to Interpreting Model Predictions", NeurIPS 2017. [arXiv:1705.07874](https://arxiv.org/abs/1705.07874)
