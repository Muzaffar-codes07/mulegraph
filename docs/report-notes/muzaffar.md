# Report notes: Muzaffar

## When does an account count as a mule? (#38)

A mule counts as positive from the moment its first scam money arrives. Before that, it is left out of training and evaluation.

The plan already left out the time before recruitment. It gave no rule for the time between recruitment and the first scam money, so we chose to leave that out too:

- Calling the account a mule would be wrong, because it hasn't handled stolen money yet.
- Calling it clean would teach the model that a freshly recruited account is normal. It would also count an early warning as a false alarm.

**Limit to mention in the report:** we don't measure how often a method flags a mule before its first scam money arrives. Such an early warning earns no credit and costs no penalty.
