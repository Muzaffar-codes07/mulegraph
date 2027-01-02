# Report draft: Muzaffar

Draft for #88, following [outline-muzaffar.md](outline-muzaffar.md). Chapter 1 and Muzaffar's parts of chapters 2 and 5 are here so far. Chapters 7 and 8 wait for the final results. `[CHECK]` marks a figure that we have only from a news report and still have to confirm in the official document. `[GAP]` marks a number that waits for a results file.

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

## Chapter 2: Literature survey (Muzaffar's part)

Section numbers come when the three parts are put together. Saharsha covers UPI fraud, NPCI and RBI. Bhanu covers explanations and existing tools.

### 2.x Graph neural networks

A graph is a set of points joined by lines. In our case the points are bank accounts, and an arrow from one to another means that the first paid the second. A graph neural network learns to describe each point by using the points around it as well as the point itself.

Hamilton, Ying and Leskovec published GraphSAGE in 2017 [5]. In one step, or *layer*, each point collects the numbers that describe its neighbours and combines them into one summary, for example by taking the average. It then joins this summary with its own numbers to get a new description. After one layer, a point knows about its direct neighbours. After two, it also knows about their neighbours. The authors used two layers in their experiments.

What makes GraphSAGE useful for us is what it learns. Many earlier methods learned a separate set of numbers for each point in one fixed graph, so they had nothing ready for a point that appeared later. GraphSAGE learns *how to combine* the neighbours, and the same recipe works for a point it has never seen. Payments change every hour and new accounts keep opening, so we need exactly that.

The paper tests GraphSAGE on scientific papers, Reddit posts and proteins, not on payments. Its good results there don't tell us that it works for finding mules. We also use it a little differently. The authors take a random sample of each point's neighbours to save time, but our weekly graphs are small enough to use all of them. We also keep the accounts that paid someone apart from the accounts that someone paid, because the direction of the money matters.

### 2.x Graphs for finding laundered money

Weber and others tried graph networks on real payments in 2019 [8]. Their data, called Elliptic, has 203,769 Bitcoin transactions. About 2% are known to be illegal, 21% are known to be legal, and the rest are unknown. They trained on the first 34 time steps and tested on the 15 that follow. This table has the scores that matter to us. F1 combines two things: how many of the alerts were right, and how many illegal transactions were found.

| Method | F1 for illegal transactions |
| --- | --- |
| Graph network (GCN) | 0.628 |
| Graph network that also keeps its original inputs (Skip-GCN) | 0.705 |
| Random forest | 0.788 |
| Random forest with the graph network's numbers added | 0.796 |

*From Table 1 of [8]. Both random forests use all 166 features.*

There are three lessons for us:

1. **A graph network isn't automatically better.** A random forest, which is a large group of decision trees, beat both graph networks. Its features already included some facts about neighbouring transactions. So we compare our method with a strong model that has no graph network, and not only with simple rules.
2. **Combining the two is possible, but the gain may be small.** The authors gave the graph network's numbers to the random forest as extra features, and say themselves that this helped only a little. MuleGraph combines the two in a similar way, with XGBoost in place of the random forest. We therefore had no reason to expect a large gain.
3. **Criminals change.** When a large illegal market closed during the test period, every method got much worse. This is one reason why we test on later days than we train on, and why we also test against gangs that hide better.

There is one important difference. They label transactions, and we label accounts.

### 2.x The AMLworld dataset

Real bank data is hard to get, because of the law, privacy and competition. Even when it is available, its labels are poor, because a lot of laundering is never found. Altman and others at IBM answered this with AMLworld [4], a simulated world of people, companies and banks, in which some of the actors launder money. Because the world is simulated, the true label of every payment is known. The authors plant eight patterns, such as money spreading from one account to many, or coming back to where it started.

We use the smallest version with more laundering, called HI-Small. It covers about 515,000 accounts and 5 million payments over ten days, and about 1 payment in 981 is laundering.

It differs from our own data in several ways:

| | AMLworld HI-Small | Our simulator |
| --- | --- | --- |
| What it imitates | Payments between people and companies, in many currencies | UPI-style payments in rupees |
| What is labelled | Payments | Accounts, and every stolen rupee |
| Victims who report a scam | No | Yes |
| Length | 10 days | 45 days |

We use it because we didn't make it. If our method worked only on our own data, this is where it would show.

The authors compared graph networks with decision trees that were given graph features computed beforehand. On HI-Small, the best graph network reached an F1 of 56.8%, and the best trees 63.2%. This is the same lesson as on the Bitcoin data. These numbers can't be compared with ours, because they score payments and we score accounts.

They also asked a question close to the second half of ours: what happens when each bank works alone? For the 30 busiest banks in each dataset, they compared banks that used only their own data with banks that shared everything. Sharing was clearly better. On one of the harder datasets, the average F1 rose from 4.9% to 20.8%.

### 2.x Following stolen money

Suppose an account holds ₹1,000 of its own money and receives ₹1,000 of stolen money. It then pays out ₹1,000. Was that the stolen money? The notes look the same, so a rule has to decide.

Anderson, Shumailov and Ahmed compare such rules for Bitcoin [9]:

| Rule | What it says | In the example |
| --- | --- | --- |
| Poison | If any of it is stolen, all of it counts as stolen | All ₹1,000 is stolen |
| Haircut | Every payment carries its share of the stolen money | ₹500 is stolen |
| First in, first out (FIFO) | What came in first goes out first | Nothing is stolen, and the stolen ₹1,000 is still in the account |

The authors prefer FIFO. They trace it to Clayton's case, an English court decision of 1816 about a failed bank, which matched withdrawals with the earliest deposits. They also found that it keeps the trace small. After one theft in 2012, haircut marked almost 5% of all Bitcoin addresses as touched by stolen money, while FIFO marked about 0.7%.

We use FIFO as our main rule, and haircut as a second one under the name *proportional*. But a smaller trace isn't always a more correct one. With real Bitcoin, nobody can check which rule is right about a given payment. In our simulator we can, because it records where every stolen rupee went. Chapter 7 compares both rules with that record. We also don't claim that Indian courts follow the English rule, because we haven't studied that.

### 2.x The gap

*This is a first version for the three of us to finish together, after all parts are written.*

These papers show that graphs can help to find laundered money, that good decision trees are hard to beat, and that banks see more together than alone. None of this is new in our project. What we didn't find in them is:

- **The setting.** They study Bitcoin and general bank transfers. We look at fast, small, UPI-style payments, where a victim is cheated and may report it hours later.
- **The daily work of an investigator.** They measure how well payments are classified. We also ask how many mules are found within 24 hours when only a few alerts can be checked each day.
- **The cost of each bank working alone, measured the same way.** AMLworld's authors showed that sharing raises the F1 score. We count the mules that are missed, and the gangs that no single bank sees completely.
- **From an alert to a freeze list.** They either find suspicious payments or trace stolen coins. We do both in one system, and check the trace against a known answer.

We don't claim that nobody has ever done these things. We only read a small part of the research.

## Chapter 5: Implementation (Muzaffar's part)

Section numbers come when the three parts are put together. Saharsha covers the simulator, API and replay. Bhanu covers the web app, the two simpler methods and the sentences for the reasons.

### 5.x Account features

Every simulated hour, we describe each account that had a payment in the last 7 days with 18 numbers, called *features*. They fall into five groups:

| Group | Examples |
| --- | --- |
| How much money moved | Payments and rupees in and out, over 24 hours and 7 days |
| How fast it left | The share of today's money that went out again, and the usual wait between money coming in and money going out |
| Who it dealt with | New senders today, different people paid, and the share of them at other banks |
| Habits | The share of payments at night, and the share in round thousands |
| The account itself | Its age, its longest quiet time before this week, and its balance compared with its usual balance |

The most important rule here is that a feature may use only payments made up to that hour. In a simulation it is easy to look into the future by accident, and the results would then look better than they are. So the code throws away all later payments in its first step, and the rest of it never sees the full list.

### 5.x Payment graph

For the same hour, we build a graph from the payments of the last 7 days. Each account is a point, and there is one arrow from A to B if A paid B, however often. Each point carries the 18 features of its account.

The graph also holds cash machines, because money that ends there is part of the pattern. They never get a place in the alert queue, since nobody can freeze a cash machine.

### 5.x The model

MuleGraph works in two steps.

**Step 1: the graph network.** It has two GraphSAGE layers, so what it says about an account depends on accounts up to two payments away. Each layer has two halves. One takes the average of the accounts that paid this one, and the other takes the average of the accounts it paid. The result is 32 numbers that describe the account's surroundings.

**Step 2: XGBoost.** This model builds many small decision trees, each one correcting the mistakes of those before it. It gets the 18 features and the 32 graph numbers, and returns one score between 0 and 1. A higher score means that the account looks more like a mule.

The two steps learn from different days. The network trains on the first 60% of the training time, and XGBoost on the rest. We did this because a network describes the data it was trained on better than it describes new data. If XGBoost learned from the same days, it would trust the 32 numbers too much.

Mules are rare, so a model could be right almost always by calling everybody honest. To prevent that, both steps give mules more weight during training, in proportion to how rare they are.

The simpler per-account model uses the same XGBoost with the same settings, but without the 32 numbers. It also learns from all training days, because it has no network to train first.

### 5.x Labels, and keeping the test fair

**When is an account a mule?** From the moment its first stolen money arrives. Before that, a future mule has no label at all. Calling it a mule would be wrong, because it hasn't done anything yet. Calling it honest would teach the model that a freshly recruited account is normal. This has a cost: a method that flags a mule early gets no credit for it.

**Which days are used for what?** Days 1–24 are for training, days 25–30 for choosing settings, and days 31–45 for the final test. The test days come last, as they would in real life.

**Which gangs are used for what?** Each gang belongs to the part in which its first stolen money arrives, and no gang is in two parts. Otherwise a model could do well by remembering accounts it had seen before.

Before we separated the gangs, we tried this on data where 350 accounts had been marked as mules at random, so there was nothing to learn. The model still scored 0.131 on the validation days, where a random guess gives 0.007, because it remembered the accounts. With separate gangs it scored 0.003, where a random guess gives 0.002. (The score is PR-AUC, which section 7.1 explains.)

### 5.x Scoring and the alert queue

All accounts are scored at every hour of the test days. An investigator can't look at thousands of scores, so each day has a queue with 50 places. The rule is:

1. An account's place depends on its highest score so far that day.
2. Accounts that were in the queue at the end of an earlier day are skipped, because someone has already seen them. So are accounts that were frozen or marked as a false alarm on an earlier day.
3. At midnight the queue is closed, and a new one starts.

The dashboard, the replay and the experiments all use the same code for this rule, so they can't disagree. In the experiments we also try smaller queues, because 50 places a day is generous for the number of mules in our data.

### 5.x Reasons for an alert

A score alone doesn't help an investigator. For each account in the queue, we work out how much each feature pushed its score up or down. The method is called SHAP [7], and XGBoost can calculate it by itself. We keep the five features that moved the score most, and Bhanu's templates turn them into sentences.

The 32 graph numbers have no meaning that a person could read. We add their effects together and show them as one reason, such as "Connected to accounts that behave like mules". This is honest, but it's also a limit: the system can say *that* the surroundings mattered, but not *which* neighbour did.

### 5.x Tracing

When a victim reports a payment, the trace follows that money forward through the accounts. It stops at the time of the report, because later payments aren't known yet. It goes at most four payments beyond the first mule, and follows money that waited up to 7 days in an account. Money that was withdrawn in cash or spent in a shop counts as lost.

Here is a small example, calculated with our own code. Mule A has ₹1,000 of its own. Mule B has nothing.

| Time | What happens | First in, first out (FIFO) | Proportional |
| --- | --- | --- | --- |
| 10:00 | The victim pays A ₹50,000 | A holds ₹50,000 of stolen money | The same |
| 10:20 | A pays B ₹30,000 | ₹29,000 of it is stolen | ₹29,411.76 of it is stolen |
| 10:40 | B withdraws ₹10,000 in cash | ₹9,000 of it is stolen | ₹9,803.92 of it is stolen |
| 13:00 | The victim reports it | Freeze ₹21,000 at A and ₹20,000 at B. ₹9,000 is lost | Freeze ₹20,588.24 at A and ₹19,607.84 at B. ₹9,803.92 is lost |

With both rules, the three amounts add up to the stolen ₹50,000. The code works in whole paise, so nothing is lost by rounding. The amount to freeze is never more than the balance of the account.

### 5.x Choices in the tracing

In the example, FIFO says that the first ₹1,000 A sends is its own money, because it was there first. That is what the rule says, but it isn't always what happens. Our simulated mules pass on the stolen money first.

We could have made the trace assume the same. It would then have scored better, but only because we had written the answer into the method. A real investigator doesn't know which money a mule meant to send. So we kept the plain rule and accepted the cost: some stolen money seems to have stayed with a mule when it had already moved on. `[GAP: how much this costs, from e3.json, after #210]`

### 5.x What went wrong first

**The network was worse than guessing.** Our first graph network scored 0.06 on the test days of a small dataset, where a random guess gives 0.09. We didn't notice at first. The full model still looked fine, because XGBoost did well with the 18 features alone.

The cause was one feature: the longest quiet time of an account. Early in the data, nobody has been quiet for long yet, so this feature was 0 for everyone in training. We scaled each feature by dividing it by how much it varied. Here we divided by almost zero, and on later days the values became about a million. Now a feature that never varies in training isn't divided at all. We also added a test that checks the network by itself, and not only the full model.

**Most test gangs were already finished.** At first we divided the gangs at random. On the full-size data, only 27 mules, from 6 gangs, then received their first stolen money during the test days. A result from 6 gangs would have been mostly luck. When we divided the gangs by the day they start, there were 104 mules from 23 gangs.

Both mistakes had the same lesson for us: a number that looks reasonable can still be wrong, so each part has to be checked by itself.

## Sources

Bhanu puts these into the report's reference list. Numbers may change there.

1. Ministry of Finance, reply in the Lok Sabha, 21 December 2026. Read in: Inc42, ["UPI Frauds Cross FY26 Tally In Eight Months Of FY27"](https://inc42.com/buzz/upi-frauds-cross-fy26-tally-in-eight-months-of-fy27/), and [Free Press Journal](https://freepressjournal.in/tech/upi-fraud-cases-surge-eightfold-to-1945-lakh-amount-involved-crosses-1700-crore-in-fy27). `[CHECK]` against the reply itself on sansad.in.
2. RBI, *Report on Trend and Progress of Banking in India 2025–26*. Read in: [Let's Data Science](https://letsdatascience.com/news/rbi-deploys-mulehunterai-mule-account-detection-tool-across-ed9abc42), 29 December 2026. `[CHECK]` against the report on rbi.org.in.
3. Digit, ["RBI deploys AI tool across banks to catch fraudsters"](https://www.digit.in/news/general/rbi-deploys-ai-tool-across-banks-to-catch-fraudsters-here-is-everything-you-should-know.html), December 2026.
4. E. Altman et al., "Realistic Synthetic Financial Transactions for Anti-Money Laundering Models", NeurIPS 2023. [arXiv:2306.16424](https://arxiv.org/abs/2306.16424)
5. W. Hamilton, R. Ying and J. Leskovec, "Inductive Representation Learning on Large Graphs", NeurIPS 2017. [arXiv:1706.02216](https://arxiv.org/abs/1706.02216)
6. T. Chen and C. Guestrin, "XGBoost: A Scalable Tree Boosting System", KDD 2016. [arXiv:1603.02754](https://arxiv.org/abs/1603.02754)
7. S. Lundberg and S.-I. Lee, "A Unified Approach to Interpreting Model Predictions", NeurIPS 2017. [arXiv:1705.07874](https://arxiv.org/abs/1705.07874)
8. M. Weber et al., "Anti-Money Laundering in Bitcoin: Experimenting with Graph Convolutional Networks for Financial Forensics", KDD Workshop on Anomaly Detection in Finance 2019. [arXiv:1908.02591](https://arxiv.org/abs/1908.02591)
9. R. Anderson, I. Shumailov and M. Ahmed, "Making Bitcoin Legal", Security Protocols Workshop 2018. [PDF](https://www.cl.cam.ac.uk/~rja14/Papers/making-bitcoin-legal.pdf)
